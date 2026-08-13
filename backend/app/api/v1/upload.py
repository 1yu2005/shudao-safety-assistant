"""
图片上传 API — 隐患现场照片 / 整改后照片上传。

端点：POST /api/v1/upload/image（需登录）
安全校验链（5 层，任一失败返回 400）：
  1. Content-Type 白名单校验
  2. 文件扩展名白名单校验
  3. 魔术字节校验（防 Content-Type 伪造）
  4. 文件大小校验（≤10MB）
  5. 保存到 UPLOAD_DIR，文件名 {uuid4}_{timestamp}.{ext}

说明：魔术字节校验使用标准库实现，避免在 Windows 上安装 libmagic 的额外依赖。
错误码：类型/扩展名/内容不符 → 2003（文件类型不支持）；大小超限 → 2002（文件解析/上传失败）。
业务码表以《03_API接口文档.md》为唯一锚点。
"""
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, UploadFile

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.response import BizException, success_response
from app.models.user import User

router = APIRouter()

# 允许的图片 MIME 类型与扩展名白名单
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp"}

# 标准库实现的魔术字节签名表：按 MIME 类型检测文件真实格式
MAGIC_SIGNATURES = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/webp": (b"RIFF",),  # WEBP 需进一步校验第 8-12 字节为 "WEBP"
}


def _detect_mime(header: bytes) -> str:
    """通过文件头字节判断真实 MIME 类型（仅支持图片白名单）。"""
    for mime, signatures in MAGIC_SIGNATURES.items():
        for sig in signatures:
            if header.startswith(sig):
                if mime == "image/webp":
                    # RIFF 头需确认容器为 WEBP
                    if len(header) >= 12 and header[8:12] == b"WEBP":
                        return mime
                    continue
                return mime
    return ""


@router.post("/image", summary="上传图片（单张）")
async def upload_image(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """上传单张图片，返回 URL 和文件名。

    校验链：Content-Type → 扩展名 → 魔术字节 → 大小 → 保存。
    """
    # 1. Content-Type 白名单校验（类型不符 → 2003 文件类型不支持）
    content_type = file.content_type or ""
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise BizException(code=2003, message=f"不支持的图片类型: {content_type}")

    # 2. 文件扩展名白名单校验（类型不符 → 2003 文件类型不支持）
    filename = file.filename or "unknown"
    if "." not in filename:
        raise BizException(code=2003, message="文件必须包含扩展名")
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise BizException(code=2003, message=f"不支持的文件扩展名: .{ext}")

    # 3. 魔术字节校验（读取前 2048 字节检测真实类型，防伪造 → 2003 文件类型不支持）
    header = await file.read(2048)
    await file.seek(0)  # 重置读指针
    real_mime = _detect_mime(header)
    if real_mime != content_type:
        raise BizException(code=2003, message="文件内容与声明的类型不匹配")

    # 4. 文件大小校验（≤ MAX_UPLOAD_SIZE_MB MB）：读取全部内容并计算长度（超限 → 2002 文件解析/上传失败）
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    content = await file.read()
    if len(content) > max_size:
        raise BizException(
            code=2002,
            message=f"文件大小超过限制（最大 {settings.MAX_UPLOAD_SIZE_MB}MB）",
        )

    # 5. 保存文件：{uuid4}_{timestamp}.{ext}，防重名 + 不可猜测
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    timestamp = int(datetime.now(timezone.utc).timestamp())
    unique_name = f"{uuid.uuid4().hex}_{timestamp}.{ext}"
    file_path = os.path.join(settings.UPLOAD_DIR, unique_name)

    with open(file_path, "wb") as f:
        f.write(content)

    # 返回相对路径 URL（前端拼接 baseURL 渲染）
    return success_response(
        data={
            "url": f"/uploads/{unique_name}",
            "filename": unique_name,
        }
    )
