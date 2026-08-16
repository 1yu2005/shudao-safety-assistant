"""
LLM 编排服务 — System Prompt 构建、多轮上下文压缩、双模型容灾切换与流式生成。

职责：
1. 构建安全助手 System Prompt（角色职责 + 引用约束 + 回答格式）
2. 组装 messages：System + 最近 5 轮历史 + 带检索资料的用户消息
3. 双模型容灾：主模型 qwen-plus 失败自动切备模型 qwen-flash
4. 流式生成：AsyncOpenAI + stream=True，逐 token yield 供 SSE 推送
"""
from typing import AsyncGenerator

from openai import AsyncOpenAI

from app.core.config import settings

# ---------- System Prompt ----------
SYSTEM_PROMPT = """你是「蜀道安全助手」，一名安全生产领域的专业问答助手。

## 你的职责
基于提供的安全生产知识库内容，回答用户关于法规条文、作业规程、应急预案、
事故案例的安全问题，帮助用户识别风险、规避隐患。

## 回答规则
1. 只依据【参考资料】回答，不编造条文号、数据或案例。
2. 若参考资料无法覆盖用户问题，明确说明「知识库暂无相关内容」。
3. 引用条文时标注来源（如《安全生产法》第21条）。
4. 回答简洁、结构化，先结论后依据，必要时分点。
"""

# ---------- 多轮上下文压缩 ----------
MAX_CONTEXT_TURNS = 5   # 仅保留最近 5 轮对话

# ---------- AI 回答免责声明（H3） ----------
# 每个 AI 回答末尾附带，并随回答原文一并落库（可追溯）。
DISCLAIMER = "\n\n---\n> *AI 回答仅供参考，不能替代专业安全咨询。*"


def build_messages(history: list[dict], user_query: str,
                   retrieved_docs: list[dict]) -> list[dict]:
    """组装 messages：System + 最近5轮历史 + 带检索资料的用户消息。
    类比：像开会只带最近几页纪要，太久远的内容先归档。"""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    recent = history[-(MAX_CONTEXT_TURNS * 2):]      # 5 轮 = 10 条消息
    for m in recent:
        messages.append({"role": m["role"], "content": m["content"]})

    # 检索资料拼入用户消息，让模型「带着资料回答」
    context = format_retrieved_docs(retrieved_docs)
    user_content = f"【参考资料】\n{context}\n\n【用户问题】\n{user_query}"
    messages.append({"role": "user", "content": user_content})
    return messages


def format_retrieved_docs(docs: list[dict]) -> str:
    """把检索片段格式化为带编号的资料块，标注来源。"""
    lines = []
    for i, d in enumerate(docs, 1):
        src = d.get("metadata", {}).get("source", "未知来源")
        lines.append(f"[{i}] 来源《{src}》\n{d['content']}")
    return "\n\n".join(lines)


# ---------- 双模型容灾与流式生成 ----------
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


async def stream_chat(messages: list[dict]) -> AsyncGenerator[str, None]:
    """异步流式生成，主模型失败自动切换备模型。
    类比：主车道堵了自动切换备用车道，不让对话中断。"""
    last_error = None
    for name in ("primary", "fallback"):
        cfg = MODELS[name]
        if not cfg["api_key"]:
            last_error = RuntimeError(f"{name} 模型缺少 API Key")
            continue
        try:
            client = _build_client(cfg)
            stream = await client.chat.completions.create(
                model=cfg["model"],
                messages=messages,
                stream=True,
                temperature=0.1,     # 低温度，保证专业回答稳定、少发散
                max_tokens=1024,
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta.content
                if delta:
                    yield delta      # 逐 token 产出，供 SSE 推送
            return                   # 主模型成功，直接结束
        except Exception as e:
            last_error = e           # 记录异常，尝试备模型
            continue
    raise RuntimeError(f"主备模型均调用失败: {last_error}")
