"""
隐患识别 Pydantic Schema 定义。

包含：
- DetectionItem：单个检测目标（bbox 4 坐标 + YOLO 信息 + VLM 语义判定）
- FormSuggestion：表单自动填充建议
- RecognitionResponse：识别接口完整响应
"""
from typing import List, Optional

from pydantic import BaseModel, Field


class DetectionItem(BaseModel):
    """单个检测目标：YOLO 定位 + VLM 语义判定。"""
    bbox: List[int] = Field(..., description="边界框像素坐标 [x1, y1, x2, y2]")
    label: str = Field(..., description="YOLO 类别标签（COCO）")
    confidence: float = Field(..., ge=0, le=1, description="YOLO 置信度")
    is_violation: bool = Field(False, description="是否判定为违规/隐患")
    reason: str = Field("", description="违规原因说明（VLM 语义判定）")
    regulation: str = Field("", description="违反的规范/条文")
    suggestion: str = Field("", description="整改建议")


class FormSuggestion(BaseModel):
    """表单自动填充建议（空串表示不填充，避免覆盖用户输入）。"""
    title: str = ""
    description: str = ""
    level: str = ""
    category: str = ""


class RecognitionResponse(BaseModel):
    """隐患识别接口完整响应。"""
    original_image_url: str = Field(..., description="原图访问 URL")
    annotated_image_url: str = Field(..., description="标注图访问 URL（带框 + 中文原因）")
    detections: List[DetectionItem] = Field(default_factory=list, description="检测结果列表")
    form_suggestion: Optional[FormSuggestion] = None


__all__ = ["DetectionItem", "FormSuggestion", "RecognitionResponse"]
