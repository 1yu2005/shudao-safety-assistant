"""
隐患识别 API 路由 — 独立功能模块「隐患识别」。

端点：POST /api/v1/recognition/detect（需登录）
流程：接收单张图片 → YOLO 定位 → VLM 语义判定 → Pillow 标注 → 返回原图/标注图 URL + 结果列表 + 表单建议。
错误码：类型/内容不符 2003、解析/超限 2002、VLM/识别失败 3001。
"""
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.rate_limit import rate_limiter
from app.core.response import BizException, success_response
from app.models.user import User
from app.schemas.recognition import RecognitionResponse
from app.services.hazard_recognizer import recognize

router = APIRouter()
_ALLOWED_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
_MAX_SIZE = 10 * 1024 * 1024  # 10MB


@router.post("/detect", summary="隐患图片智能识别（YOLO + VLM，D6 限流）")
async def detect_hazard(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    _: None = Depends(rate_limiter("recognition", settings.RATE_LIMIT_RECOGNITION_MAX)),
):
    """
    上传图片，返回带框标注图 URL、原图 URL、识别结果列表与表单自动填充建议。
    """
    # 1. 文件校验（与 /upload/image 一致的校验链）
    if file.content_type not in _ALLOWED_TYPES:
        raise BizException(code=2003, message=f"仅支持 JPEG/PNG/GIF/WEBP 图片")
    content = await file.read()
    if not content:
        raise BizException(code=2002, message="上传文件为空")
    if len(content) > _MAX_SIZE:
        raise BizException(code=2002, message="文件大小超过限制（最大 10MB）")

    # 2. 落临时文件 → 识别流水线 → 清理
    suffix = Path(file.filename or "image.jpg").suffix or ".jpg"
    temp_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            temp_path = tmp.name
        result = await recognize(temp_path)
        # 显式构造响应 Schema，保证字段契约稳定
        resp = RecognitionResponse(**result)
        return success_response(data=resp.model_dump())
    except BizException:
        raise
    except RuntimeError as exc:
        # YOLO 模型未安装 / VLM 配置缺失等运行环境问题
        raise BizException(code=3001, message=str(exc), http_status=503) from exc
    except Exception as exc:
        raise BizException(code=3001, message="隐患识别失败", http_status=500) from exc
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)
