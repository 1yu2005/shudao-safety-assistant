"""认证 API — 注册 / 登录 / 登出 / 获取当前用户。"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.redis import get_redis
from app.core.response import BizException, success_response
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, UserInfo

router = APIRouter()


@router.post("/register")
async def register(
    req: RegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    # 1. 查重
    result = await db.execute(select(User).where(User.username == req.username))
    if result.scalar_one_or_none() is not None:
        raise BizException(code=1004, message="用户名已存在")

    # 2. 创建用户（role 服务端硬编码为 "employee"）
    user = User(
        username=req.username,
        password_hash=hash_password(req.password),
        real_name=req.real_name,
        role="employee",
        department=req.department,
        phone=req.phone,
        email=req.email,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    # 3. 签发 Token（注册即登录）
    access_token = create_access_token(user.id)

    return success_response(
        data={
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": settings.JWT_EXPIRE_HOURS * 3600,
            "user": UserInfo.model_validate(user).model_dump(),
        }
    )


@router.post("/login")
async def login(
    req: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    # 1. 查用户
    result = await db.execute(select(User).where(User.username == req.username))
    user = result.scalar_one_or_none()

    # 2. 校验密码（用户不存在与密码错误返回相同错误，防止枚举攻击）
    if user is None or not verify_password(req.password, user.password_hash):
        raise BizException(code=1002, message="用户名或密码错误", http_status=401)

    # 3. 检查账号是否被禁用
    if not user.is_active:
        raise BizException(code=1003, message="账号已被禁用", http_status=403)

    # 4. 签发 Token
    access_token = create_access_token(user.id)

    return success_response(
        data={
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": settings.JWT_EXPIRE_HOURS * 3600,
            "user": UserInfo.model_validate(user).model_dump(),
        }
    )


@router.post("/logout")
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    # 提取 Token
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "")

    # 计算剩余有效期，写入黑名单
    payload = decode_access_token(token)
    if payload:
        exp_timestamp = payload.get("exp", 0)
        now = datetime.now(timezone.utc).timestamp()
        remaining = int(exp_timestamp - now)
        if remaining > 0:
            redis = get_redis()
            await redis.setex(f"blacklist:{token}", remaining, "1")

    return success_response(data=None, message="已登出")


@router.get("/me")
async def get_me(
    current_user: User = Depends(get_current_user),
):
    return success_response(
        data=UserInfo.model_validate(current_user).model_dump()
    )
