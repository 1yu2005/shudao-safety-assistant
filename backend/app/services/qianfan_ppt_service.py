"""百度千帆 AI PPT 生成服务（PPT 工坊主生成引擎）。

职责：
1. 将现有 JSON 大纲转换为百度要求的 markdown 大纲（outline_to_markdown）
2. 调用 generate_ppt_by_outline，SSE 流式读取生成状态并回调进度（generate）
3. is_end 后立即下载 ppt_url 到本地输出目录（download_ppt）
4. 每日免费额度计数（Redis，key=qianfan:ppt:daily:{date}，复用 rate_limit 计数模式）

约定：本服务任一步骤失败向上抛异常，由 ppt.py 调度层捕获并回退本地渲染引擎（兜底）。
"""
import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Tuple

import httpx
from loguru import logger

from app.core.config import settings
from app.core.redis import get_redis
from app.core.response import BizException


class QianfanPPTService:
    """百度千帆 AI PPT 生成服务（主引擎）"""

    def __init__(self):
        self.base_url = settings.QIANFAN_PPT_BASE_URL.rstrip("/")
        self.api_key = settings.QIANFAN_PPT_API_KEY

    # ---------- 基础能力 ----------

    def is_configured(self) -> bool:
        """百度 Key 是否已配置（未配置则直接走本地渲染兜底）。"""
        return bool(self.api_key)

    @staticmethod
    def outline_to_markdown(outline: dict) -> str:
        """现有 JSON 大纲 → 百度要求的 markdown 大纲。

        结构：# {title} + 每页一行 * {slide.title}（保留用户编辑后的标题）。
        百度 AI 会基于大纲自动组织每页内容与排版。
        """
        if not isinstance(outline, dict):
            raise BizException(3003, "PPT大纲格式不正确")
        title = (outline.get("title") or "").strip()
        lines = [f"# {title}", ""]
        for slide in outline.get("slides", []):
            slide_title = (slide.get("title") or "").strip()
            # 过滤默认占位标题，避免把编辑器中未填写的新页传入
            if slide_title and slide_title != "新页面":
                lines.append(f"* {slide_title}")
        return "\n".join(lines)

    # ---------- 每日免费额度（Redis 计数） ----------

    @staticmethod
    def _quota_key() -> str:
        """今日额度 Redis key（按本地日期滚动）。"""
        today = datetime.now().strftime("%Y-%m-%d")
        return f"qianfan:ppt:daily:{today}"

    async def get_daily_quota(self) -> Tuple[int, int]:
        """返回今日已用次数与上限。"""
        redis = get_redis()
        used = int(await redis.get(self._quota_key()) or 0)
        return used, settings.QIANFAN_PPT_DAILY_LIMIT

    async def consume_quota(self) -> bool:
        """占用一次额度（INCR + 首次设置 24h 过期）；返回是否未超限。"""
        redis = get_redis()
        key = self._quota_key()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, 86400)
        return count <= settings.QIANFAN_PPT_DAILY_LIMIT

    # ---------- 主生成（SSE 流式） ----------

    @staticmethod
    def _map_status(status: str, content_count: int) -> Tuple[int, str]:
        """百度 SSE status 文本 → (progress, detail)，供前端进度条展示。"""
        if "大纲" in status:
            return 10, status
        if "导出" in status or "PPT" in status:
            return 80, status
        if "内容" in status:
            # 内容生成阶段按收到帧数递增（20~75）
            return min(20 + content_count * 5, 75), status
        return 15, status

    async def generate(
        self,
        outline_md: str,
        query: str,
        title: str,
        progress_cb: Callable[[int, str], None],
    ) -> str:
        """调用 generate_ppt_by_outline，SSE 流式读取直到 is_end。

        返回最终 data.ppt_url；异常或流提前结束抛 BizException（调度层回退本地引擎）。
        """
        url = f"{self.base_url}/generate_ppt_by_outline"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "query_id": 0,  # 未使用百度大纲接口，两字段置 0
            "chat_id": 0,
            "outline": outline_md,
            "query": query,
            "title": title,
            "style_id": settings.QIANFAN_PPT_STYLE_ID,
            "tpl_id": settings.QIANFAN_PPT_TPL_ID,
        }

        logger.info("调用百度 AI PPT 生成: title={}", title)
        timeout = httpx.Timeout(
            connect=10, read=settings.QIANFAN_PPT_TIMEOUT, write=10, pool=10
        )
        content_count = 0
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str:
                        continue
                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    if data.get("is_end"):
                        ppt_url = ((data.get("data") or {}).get("ppt_url") or "").strip()
                        if not ppt_url:
                            raise BizException(3001, "百度 AI PPT 未返回下载地址")
                        logger.info("百度 AI PPT 生成完成: title={}", title)
                        return ppt_url

                    status = (data.get("status") or "").strip()
                    if status:
                        if "内容" in status:
                            content_count += 1
                        progress, detail = self._map_status(status, content_count)
                        progress_cb(progress, detail)

        # SSE 流正常结束但未收到 is_end，视为失败
        raise BizException(3001, "百度 AI PPT 生成未完成（流提前结束）")

    # ---------- 下载落盘 ----------

    async def download_ppt(self, ppt_url: str, project_id: int, user_id: int) -> str:
        """立即下载 ppt_url（外链有时效）到本地输出目录并返回本地路径。

        目录结构与本地引擎一致：{PPT_OUTPUT_DIR}/{user_id}/{project_id}.pptx。
        """
        output_dir = Path(settings.PPT_OUTPUT_DIR) / str(user_id)
        output_dir.mkdir(parents=True, exist_ok=True)
        file_path = output_dir / f"{project_id}.pptx"

        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=120, write=30, pool=10)) as client:
            resp = await client.get(ppt_url)
            resp.raise_for_status()

        if not resp.content:
            raise BizException(3001, "百度 AI PPT 下载文件为空")

        file_path.write_bytes(resp.content)
        logger.info("百度 PPT 已落盘: {}", file_path)
        return str(file_path)


# 进程内单例（与 PPTService / PPTGenerator 一致）
qianfan_ppt_service = QianfanPPTService()
