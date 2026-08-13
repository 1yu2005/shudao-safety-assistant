"""YOLOv8 隐患图片检测服务，模型按需单例加载。"""

from pathlib import Path
from typing import Any

from app.core.config import settings

_model: Any | None = None


def _get_model():
    global _model
    if _model is None:
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError("未安装 ultralytics，请安装后启用图片检测") from exc
        _model = YOLO(settings.YOLO_MODEL_PATH)
    return _model


def detect(image_path: str | Path) -> list[dict[str, Any]]:
    """返回标签、置信度和原图像素坐标系中的 xyxy 边界框。"""
    result = _get_model()(str(image_path), conf=settings.YOLO_CONFIDENCE, verbose=False)[0]
    names = result.names
    detections: list[dict[str, Any]] = []
    for box in result.boxes:
        cls_id = int(box.cls[0].item())
        detections.append({
            "label": str(names[cls_id]),
            "confidence": round(float(box.conf[0].item()), 4),
            "bbox": [round(float(value), 2) for value in box.xyxy[0].tolist()],
        })
    return detections
