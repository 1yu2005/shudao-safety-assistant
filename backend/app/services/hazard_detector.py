"""YOLOv8 隐患图片检测服务，模型按需单例加载。"""

import os
from pathlib import Path
from typing import Any

from app.core.config import settings

# ultralytics 默认将配置写入 %APPDATA%\Ultralytics，受限环境（沙箱/无写权限）
# 下会因拒绝访问而导入失败。此处重定向到项目内可写目录（8.x 使用 YOLO_CONFIG_DIR）。
_config_dir = os.getenv("YOLO_CONFIG_DIR") or str(Path(__file__).resolve().parents[2] / ".ultralytics")
os.environ["YOLO_CONFIG_DIR"] = _config_dir
os.environ["ULTRALYTICS_DIR"] = _config_dir
os.makedirs(_config_dir, exist_ok=True)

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
