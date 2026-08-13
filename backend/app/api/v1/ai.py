"""Day3 图片隐患检测接口。"""

import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile

from app.core.deps import get_current_user
from app.core.response import BizException, success_response
from app.models.user import User
from app.services.hazard_detector import detect

router = APIRouter()
_ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}


@router.post("/detect_hazard", summary="YOLO 图片隐患检测")
async def detect_hazard(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    if file.content_type not in _ALLOWED_TYPES:
        raise BizException(code=2003, message="仅支持 JPEG、PNG、WEBP 图片")

    suffix = Path(file.filename or "image.jpg").suffix or ".jpg"
    content = await file.read()
    if not content:
        raise BizException(code=2002, message="上传文件为空")
    if len(content) > 10 * 1024 * 1024:
        raise BizException(code=2002, message="文件大小超过限制（最大 10MB）")

    temp_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name
        return success_response(data={"detections": detect(temp_path)})
    except RuntimeError as exc:
        raise BizException(code=3001, message=str(exc), http_status=503) from exc
    except Exception as exc:
        raise BizException(code=3001, message="图片检测失败", http_status=500) from exc
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)
