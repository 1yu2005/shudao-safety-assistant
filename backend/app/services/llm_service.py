"""
LLM 统一调用服务（F10 AI 成本治理）。

目的：收敛所有 LLM SDK 直调点（此前散落在 chat_service / ppt_service），统一提供：
- 双模型容灾（主 qwen-plus → 备 qwen-flash，沿用 chat_service.MODELS 配置）
- 调用耗时/次数指标（F3：llm_calls_total / llm_duration_seconds）
- 成本与用量落库（LlmCallLog 表：token 数、成本、耗时、结果）
- 大纲生成缓存（相同 prompt 命中 Redis 直接返回，省成本）

约定：
- 新增 LLM 调用一律走本模块的 llm_chat_completion / llm_stream，
  禁止直接 new AsyncOpenAI 散落业务代码
- token 数优先取响应 usage；缺失时按「中文字符数」估算并标记 estimated
"""
import hashlib
import time
from typing import AsyncGenerator

from openai import AsyncOpenAI

from app.core.config import settings
from app.core.database import async_session
from app.core.redis import get_redis

# ---------- 双模型容灾配置 ----------
# 主备模型配置：key 与 base_url 均从 settings（.env）读取。
# 主模型 qwen-plus（DashScope），备用模型 qwen-flash（aigc-api 聚合端点）。
# 两个端点均为 OpenAI 兼容，base_url 均不以 /chat/completions 结尾。
MODELS = {
    "primary": {
        "model": settings.LLM_MODEL,          # qwen-plus（通义千问主模型）
        "api_key": settings.DASHSCOPE_API_KEY,
        "base_url": settings.DASHSCOPE_BASE_URL,
    },
    "fallback": {
        "model": settings.LLM_BACKUP_MODEL,   # qwen-flash（通义千问备用模型）
        "api_key": settings.QWEN_FLASH_API_KEY,
        "base_url": settings.QWEN_FLASH_BASE_URL,
    },
}


def _build_client(cfg: dict) -> AsyncOpenAI:
    return AsyncOpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])


# ---------- token 估算与成本 ----------

def estimate_tokens(text: str) -> int:
    """按字符数估算 token：中英混排经验值——每 2 字符约 1 token。"""
    if not text:
        return 0
    return max(1, len(text) // 2)


def calc_cost(prompt_tokens: int, completion_tokens: int) -> float:
    """按配置单价计算成本（元）：输入/输出单价 × 千 token。"""
    cost = (
        prompt_tokens * settings.LLM_PRICE_PROMPT_PER_1K
        + completion_tokens * settings.LLM_PRICE_COMPLETION_PER_1K
    ) / 1000.0
    return round(cost, 6)


def _prompt_hash(messages: list[dict]) -> str:
    """对 messages 内容做 SHA-256 摘要（缓存键与命中分析用）。"""
    raw = "".join(m.get("content", "") for m in messages)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------- 指标（F3） ----------

def _inc_llm_metric(scene: str, model: str, status: str, duration: float) -> None:
    """更新 LLM 调用指标（计数器 + 耗时直方图）。"""
    from app.core.metrics import llm_calls_total, llm_duration_seconds

    llm_calls_total.labels(scene=scene, model=model, status=status).inc()
    llm_duration_seconds.labels(scene=scene).observe(duration)


# ---------- 用量落库（F10） ----------

async def record_llm_usage(
    scene: str,
    model: str,
    status: str,
    prompt_tokens: int,
    completion_tokens: int,
    duration_ms: int,
    user_id: int | None = None,
    prompt_hash: str | None = None,
    error: str | None = None,
    estimated: bool = False,
) -> None:
    """将一次 LLM 调用写入 LlmCallLog（独立会话，不影响业务事务）。

    失败仅告警不抛出——日志写入不能拖垮主流程。
    """
    if not settings.LLM_LOG_ENABLED:
        return
    try:
        from app.models.llm_call_log import LlmCallLog

        async with async_session() as session:
            session.add(
                LlmCallLog(
                    user_id=user_id,
                    scene=scene,
                    model=model,
                    status=status,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    cost=calc_cost(prompt_tokens, completion_tokens),
                    estimated=estimated,
                    duration_ms=duration_ms,
                    prompt_hash=prompt_hash,
                    error=(error or "")[:2000] if error else None,
                )
            )
            await session.commit()
    except Exception as e:  # 记录失败不阻断业务
        from loguru import logger

        logger.warning("LLM 用量记录失败 scene={} err={}", scene, e)


# ---------- 非流式调用（PPT 等长文生成） ----------

async def llm_chat_completion(
    messages: list[dict],
    scene: str,
    max_tokens: int = 2048,
    user_id: int | None = None,
    temperature: float = 0.1,
) -> str:
    """非流式 LLM 调用：双模型容灾 + 超时 + 用量记录 + 指标。

    全部失败时抛出 RuntimeError（由调用方决定是否降级）。
    """
    start = time.time()
    last_error: Exception | None = None
    last_model = ""
    for name in ("primary", "fallback"):
        cfg = MODELS[name]
        if not cfg["api_key"]:
            last_error = RuntimeError(f"{name} 模型缺少 API Key")
            last_model = cfg["model"]
            continue
        try:
            client: AsyncOpenAI = _build_client(cfg)
            resp = await client.chat.completions.create(
                model=cfg["model"],
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=settings.LLM_TIMEOUT_SECONDS,
            )
            text = (resp.choices[0].message.content or "").strip()
            usage = getattr(resp, "usage", None)
            # 只要 usage 存在且任一 token 数 > 0，即视为真实用量（非估算）；
            # 仅以 prompt_tokens 判 0 会把「空输入但有真实输出」误标成估算。
            usage_available = usage is not None and bool(
                getattr(usage, "prompt_tokens", 0) or getattr(usage, "completion_tokens", 0)
            )
            # token 优先取响应 usage；缺失时按字符估算（estimated=True 标记供成本统计区分）
            prompt_tokens = getattr(usage, "prompt_tokens", 0) or estimate_tokens(
                "".join(m.get("content", "") for m in messages)
            )
            completion_tokens = getattr(usage, "completion_tokens", 0) or estimate_tokens(text)
            duration_ms = int((time.time() - start) * 1000)
            await record_llm_usage(
                scene=scene,
                model=cfg["model"],
                status="ok",
                prompt_tokens=int(prompt_tokens),
                completion_tokens=int(completion_tokens),
                duration_ms=duration_ms,
                user_id=user_id,
                prompt_hash=_prompt_hash(messages),
                estimated=not usage_available,
            )
            _inc_llm_metric(scene, cfg["model"], "ok", duration_ms / 1000)
            return text
        except Exception as e:
            last_error = e
            last_model = cfg["model"]
            continue
    # 主备均失败：记录一次 error 用量（模型取最后尝试的）
    duration_ms = int((time.time() - start) * 1000)
    await record_llm_usage(
        scene=scene,
        model=last_model,
        status="error",
        prompt_tokens=0,
        completion_tokens=0,
        duration_ms=duration_ms,
        user_id=user_id,
        prompt_hash=_prompt_hash(messages),
        error=str(last_error),
    )
    _inc_llm_metric(scene, last_model, "error", duration_ms / 1000)
    raise RuntimeError(f"主备模型均调用失败: {last_error}")


# ---------- 流式调用（AI 对话 SSE） ----------

async def llm_stream(
    messages: list[dict],
    scene: str,
    max_tokens: int = 1024,
    user_id: int | None = None,
    temperature: float = 0.1,
) -> AsyncGenerator[str, None]:
    """流式 LLM 调用：主模型失败自动切备模型，流结束后记录用量与指标。

    类比：主车道堵了自动切换备用车道，不让对话中断。
    """
    start = time.time()
    last_error: Exception | None = None
    last_model = ""
    for name in ("primary", "fallback"):
        cfg = MODELS[name]
        if not cfg["api_key"]:
            last_error = RuntimeError(f"{name} 模型缺少 API Key")
            last_model = cfg["model"]
            continue
        try:
            client: AsyncOpenAI = _build_client(cfg)
            stream = await client.chat.completions.create(
                model=cfg["model"],
                messages=messages,
                stream=True,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=settings.LLM_TIMEOUT_SECONDS,
            )
            collected: list[str] = []
            async for chunk in stream:
                delta = chunk.choices[0].delta.content
                if delta:
                    collected.append(delta)
                    yield delta
            # 流结束：按实际输出估算用量并记录（SSE 分片无 usage，恒标记估算）
            text = "".join(collected)
            duration_ms = int((time.time() - start) * 1000)
            await record_llm_usage(
                scene=scene,
                model=cfg["model"],
                status="ok",
                prompt_tokens=estimate_tokens(
                    "".join(m.get("content", "") for m in messages)
                ),
                completion_tokens=estimate_tokens(text),
                duration_ms=duration_ms,
                user_id=user_id,
                prompt_hash=_prompt_hash(messages),
                estimated=True,
            )
            _inc_llm_metric(scene, cfg["model"], "ok", duration_ms / 1000)
            return
        except Exception as e:
            last_error = e
            last_model = cfg["model"]
            continue
    duration_ms = int((time.time() - start) * 1000)
    await record_llm_usage(
        scene=scene,
        model=last_model,
        status="error",
        prompt_tokens=0,
        completion_tokens=0,
        duration_ms=duration_ms,
        user_id=user_id,
        prompt_hash=_prompt_hash(messages),
        error=str(last_error),
    )
    _inc_llm_metric(scene, last_model, "error", duration_ms / 1000)
    raise RuntimeError(f"主备模型均调用失败: {last_error}")


# ---------- 大纲生成缓存（F10：相同 prompt 免重复调用） ----------

def _cache_key(scene: str, prompt: str) -> str:
    """构造 Redis 缓存键：llm:cache:{scene}:{prompt_sha256前16位}。"""
    return f"llm:cache:{scene}:{hashlib.sha256(prompt.encode('utf-8')).hexdigest()[:16]}"


async def get_llm_cache(scene: str, prompt: str) -> str | None:
    """读取 LLM 缓存命中值（无缓存/Redis 不可用时返回 None，不影响主流程）。"""
    try:
        redis = get_redis()
        value = await redis.get(_cache_key(scene, prompt))
        return value if value else None
    except Exception:
        return None


async def set_llm_cache(scene: str, prompt: str, value: str) -> None:
    """写入 LLM 缓存（带 TTL），失败仅告警。"""
    try:
        redis = get_redis()
        await redis.set(
            _cache_key(scene, prompt), value, ex=settings.LLM_CACHE_TTL_SECONDS
        )
    except Exception:
        pass
