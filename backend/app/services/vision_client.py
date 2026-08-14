"""
VLM 客户端 — OpenAI 兼容多模态图片理解，用于隐患语义判定。

职责：
1. 接收单张裁剪区域的图片 bytes + mime
2. 以 data URL 形式发送给视觉大模型（智谱 glm-4.6v，OpenAI 兼容协议）
3. 解析返回 JSON（剥离 markdown 代码块包裹，容错字段拼写差异）

容错说明：
- 实测 glm-4v-flash 会将 "is_violation" 拼写为 "is_viation"，此处做键名归一化。
- 实测 glm-4.6v 返回 content 前可能带换行，json.loads 前需 strip。
"""
import base64
import json
import re

import httpx

from app.core.config import settings

# VLM 偶发字段拼写差异 → 归一化到标准键
_KEY_ALIASES = {
    "is_viation": "is_violation",
    "is_violation": "is_violation",
}


def _extract_json(text: str) -> dict:
    """剥离 ```json ... ``` 包裹后解析，兼容 VLM 偶发 markdown 包裹。"""
    text = text.strip()
    match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    if match:
        text = match.group(1)
    return json.loads(text)


def _normalize(analysis: dict) -> dict:
    """字段键名归一化 + 默认值兜底。"""
    normalized = {k: "" for k in ("is_violation", "reason", "regulation", "suggestion")}
    for raw_key, value in analysis.items():
        key = _KEY_ALIASES.get(raw_key, raw_key)
        normalized[key] = value
    # 布尔化 is_violation（VLM 可能输出 "true"/"True"/1）
    raw_flag = normalized["is_violation"]
    if isinstance(raw_flag, str):
        normalized["is_violation"] = raw_flag.strip().lower() in ("true", "1", "yes", "是")
    elif isinstance(raw_flag, (int, float)):
        normalized["is_violation"] = bool(raw_flag)
    return normalized


async def analyze_region(image_bytes: bytes, mime: str = "image/jpeg") -> dict:
    """对单个裁剪区域进行违规判定，返回 {is_violation, reason, regulation, suggestion}。

    调用失败时抛出异常，由编排层捕获降级（仅保留 YOLO 框）。
    """
    b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": settings.VLM_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                    {
                        "type": "text",
                        "text": (
                            "你是工地安全巡检员。请判断图中区域是否存在不安全行为或物的不安全状态。"
                            "仅输出 JSON，不要多余文字。格式："
                            '{"is_violation": true/false, "reason": "违规原因", '
                            '"regulation": "违反的规范条文", "suggestion": "整改建议"}'
                        ),
                    },
                ],
            }
        ],
        "temperature": 0.1,
    }
    async with httpx.AsyncClient(timeout=settings.VLM_TIMEOUT_SECONDS) as client:
        resp = await client.post(
            f"{settings.VLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {settings.VLM_API_KEY}"},
            json=payload,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        return _normalize(_extract_json(content))
