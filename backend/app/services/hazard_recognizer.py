"""
隐患识别编排服务 — YOLOv8 定位 → 裁剪 → VLM 语义判定 → Pillow 标注。

流水线：
1. 复用 hazard_detector.detect() 做目标检测（输出 COCO 类别框）
2. 对置信度 ≥ VLM_MIN_CONFIDENCE 的框裁剪区域，调用 vision_client.analyze_region()
3. VLM 判定违规的区域，用 Pillow 在原图画红框 + 中文原因标签
4. 保存原图副本与标注图到 uploads/recognition/
5. 汇总 detections + form_suggestion 返回

容错：
- VLM 单区域失败 → 该区域降级为仅 YOLO 框（is_violation=False, reason 空）
- VLM 全部失败 → 仍返回标注图 + 空 form_suggestion
- 中文字体加载失败 → 降级英文 label
"""
import io
import os
import uuid
from datetime import datetime, timezone
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.core.config import settings
from app.services.hazard_detector import detect as yolo_detect
from app.services.vision_client import analyze_region

# 中文字体候选（G1：优先使用配置的 FONT_PATH，缺省时回退内置 Windows 候选链）
_FONT_CANDIDATES: list[str] = []
if settings.FONT_PATH:
    # 配置目录下尝试常见中文字体文件名（Linux Docker 环境部署时配置 FONT_PATH）
    for _name in ("msyh.ttc", "simhei.ttf", "NotoSansCJK-Regular.ttc", "wqy-microhei.ttc"):
        _FONT_CANDIDATES.append(os.path.join(settings.FONT_PATH, _name))
_FONT_CANDIDATES += [
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
]
_LABEL_MAX_LEN = 20  # 框上标签最长字符数，超出截断加省略号


def _load_font(size: int) -> ImageFont.ImageFont:
    """加载系统中文字体，找不到则降级默认字体（仅支持英文）。"""
    for path in _FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _crop_to_jpeg(img: Image.Image, bbox: list[int]) -> bytes:
    """按 bbox 裁剪区域并转为 JPEG bytes（VLM 输入用）。"""
    crop = img.crop(bbox)
    buf = io.BytesIO()
    crop.convert("RGB").save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _draw_boxes(img: Image.Image, detections: list[dict]) -> Image.Image:
    """在原图副本上画红框 + 顶部中文标签（仅违规区域标注）。"""
    draw = ImageDraw.Draw(img)
    font = _load_font(16)
    for d in detections:
        if not d.get("is_violation"):
            continue
        x1, y1, x2, y2 = d["bbox"]
        draw.rectangle([x1, y1, x2, y2], outline="#f5222d", width=3)
        label = d.get("reason") or d.get("label") or ""
        if len(label) > _LABEL_MAX_LEN:
            label = label[:_LABEL_MAX_LEN - 1] + "…"
        if label:
            draw.text((x1, max(0, y1 - 20)), label, fill="#f5222d", font=font)
    return img


def _build_form_suggestion(detections: list[dict]) -> dict[str, str]:
    """根据识别结果生成表单预填建议；无违规时返回空串（前端不覆盖用户输入）。"""
    violations = [d for d in detections if d.get("is_violation")]
    if not violations:
        return {"title": "", "description": "", "level": "", "category": ""}
    first = violations[0]
    title = first.get("reason") or f"检测到{len(violations)}处不规范操作"
    description = "；".join(
        f"{d.get('reason', '不规范操作')}（建议：{d.get('suggestion', '—')}）" for d in violations
    )
    # 分类启发式：违规原因含“人”字按人的不安全行为归类，否则归为物的不安全状态（用户可在表单中修改）
    category = "human" if any("人" in (d.get("reason") or "") for d in violations) else "object"
    return {
        "title": title,
        "description": description,
        "level": "major",  # 默认较大隐患，用户可修改
        "category": category,
    }


async def recognize(image_path: str) -> dict[str, Any]:
    """执行完整识别流水线，返回原图/标注图 URL、detections、form_suggestion。"""
    # 1. YOLOv8 定位
    raw = yolo_detect(image_path)
    img = Image.open(image_path)

    # 2. 逐区域裁剪 → VLM 判定
    detections: list[dict] = []
    for item in raw:
        if item["confidence"] < settings.VLM_MIN_CONFIDENCE:
            continue
        bbox = [int(v) for v in item["bbox"]]
        analysis = {"is_violation": False, "reason": "", "regulation": "", "suggestion": ""}
        try:
            crop_bytes = _crop_to_jpeg(img, bbox)
            analysis = await analyze_region(crop_bytes)
        except Exception:
            # VLM 失败不阻断识别，仅保留 YOLO 框
            pass
        detections.append({**item, "bbox": bbox, **analysis})

    # 3. 保存原图副本与标注图（uploads/recognition/）
    ts = int(datetime.now(timezone.utc).timestamp())
    suffix = os.path.splitext(image_path)[1].lower() or ".jpg"
    rec_dir = os.path.join(settings.UPLOAD_DIR, "recognition")
    os.makedirs(rec_dir, exist_ok=True)
    name = f"{uuid.uuid4().hex}_{ts}"
    orig_name = f"{name}{suffix}"
    annotated_name = f"{name}_annotated.jpg"
    img.save(os.path.join(rec_dir, orig_name))
    annotated = _draw_boxes(img.copy(), detections)
    annotated.convert("RGB").save(os.path.join(rec_dir, annotated_name), format="JPEG", quality=92)

    # 4. 汇总表单建议
    form_suggestion = _build_form_suggestion(detections)
    return {
        "original_image_url": f"/uploads/recognition/{orig_name}",
        "annotated_image_url": f"/uploads/recognition/{annotated_name}",
        "detections": detections,
        "form_suggestion": form_suggestion,
    }
