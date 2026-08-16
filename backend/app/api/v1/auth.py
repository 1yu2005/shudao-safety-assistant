"""认证 API — 注册 / 登录 / 登出 / 获取当前用户 / 修改密码 / 编辑个人信息。"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, func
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
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    UserInfo,
    ChangePasswordRequest,
    UpdateProfileRequest,
)
from app.services.audit_service import record_audit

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

    # 2. 创建用户（role 服务端硬编码为 "employee"；D9：启用审批时默认待审批）
    user = User(
        username=req.username,
        password_hash=hash_password(req.password),
        real_name=req.real_name,
        role="employee",
        department=req.department,
        phone=req.phone,
        email=req.email,
        approval_status="pending" if settings.REGISTER_APPROVAL_ENABLED else "approved",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    # 3. 启用审批：不签发 token、不自动登录，等管理员审批
    if settings.REGISTER_APPROVAL_ENABLED:
        return success_response(message="注册成功，请等待管理员审批后登录")

    # 4. 关闭审批：保持原「注册即登录」行为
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
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """登录。D1：连续失败达到阈值后按「用户名+IP」临时锁定，防暴力破解。
    D9：审批未通过（pending/rejected）的账号拒绝登录。C1：成功登录更新 last_login。"""
    redis = get_redis()
    ip = request.client.host if request.client else "unknown"
    fail_key = f"login_fail:{req.username}:{ip}"

    # 1. 锁定检查：达到阈值直接拒绝（在查库前执行，减少无效 DB 查询）
    fail_count = await redis.get(fail_key)
    if fail_count is not None and int(fail_count) >= settings.LOGIN_FAIL_MAX_ATTEMPTS:
        ttl = await redis.ttl(fail_key)
        # 剩余分钟向上取整（如 900s→15 分钟），避免精确整分钟时多报 1 分钟
        remain_minutes = max(1, (ttl + 59) // 60) if ttl > 0 else 1
        raise BizException(
            code=1006,
            message=f"账号暂时锁定，请 {remain_minutes} 分钟后重试",
            http_status=429,
        )

    # 2. 查用户
    result = await db.execute(select(User).where(User.username == req.username))
    user = result.scalar_one_or_none()

    # 3. 校验密码（用户不存在与密码错误返回相同错误，防止枚举攻击）
    if user is None or not verify_password(req.password, user.password_hash):
        # 失败计数 +1（滑动窗口重置 TTL）；用户名不存在同样计数，
        # 但 key 按 username 隔离，避免攻击者构造不存在用户名锁定真实账号
        pipe = redis.pipeline()
        pipe.incr(fail_key)
        pipe.expire(fail_key, settings.LOGIN_LOCK_SECONDS)
        await pipe.execute()
        raise BizException(code=1002, message="用户名或密码错误", http_status=401)

    # 4. 检查账号是否被禁用
    if not user.is_active:
        raise BizException(code=1003, message="账号已被禁用", http_status=403)

    # 5. D9 审批状态检查（密码正确后再提示，避免暴露审批信息给未授权探测）
    if user.approval_status == "pending":
        raise BizException(code=1008, message="账号待管理员审批，请耐心等待", http_status=403)
    if user.approval_status == "rejected":
        raise BizException(code=1009, message="注册申请已被拒绝，请联系管理员", http_status=403)

    # 6. 登录成功：清零失败计数，避免历史失败误锁
    await redis.delete(fail_key)

    # 7. 更新最后登录时间（DB 服务器时间，与 created_at/updated_at 口径一致）
    user.last_login = func.now()
    await db.commit()
    # commit 后 last_login 是 SQL 表达式对象（expire_on_commit=False 不自动刷新），
    # 显式 refresh 使其变为真实 datetime，避免后续序列化/比较踩到表达式对象
    await db.refresh(user, attribute_names=["last_login"])

    # 8. 签发 Token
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


@router.put("/me/password")
async def change_password(
    req: ChangePasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """修改密码（B3）：验证旧密码通过后更新为新密码，并写入审计日志。"""
    # 1. 校验旧密码（与登录失败同码 401，避免暴露额外信息）
    if not verify_password(req.old_password, current_user.password_hash):
        raise BizException(code=1002, message="旧密码错误", http_status=401)

    # 2. 两次新密码一致性与「新旧不同」已在 schema model_validator 校验

    # 3. 更新密码哈希并持久化（审计不记录明文/哈希，只记状态）
    current_user.password_hash = hash_password(req.new_password)
    await record_audit(
        db,
        user_id=current_user.id,
        action_type="password_change",
        target_type="user",
        target_id=current_user.id,
        details={"changed": True},
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent", ""),
    )
    await db.commit()
    return success_response(message="密码修改成功")


@router.put("/me")
async def update_profile(
    req: UpdateProfileRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """编辑个人信息（B4）：仅更新显式传入的非敏感字段，返回最新用户信息。"""
    payload = req.model_dump(exclude_unset=True)
    for field, value in payload.items():
        if value is not None:
            setattr(current_user, field, value)

    await db.commit()
    await db.refresh(current_user)
    return success_response(
        data=UserInfo.model_validate(current_user).model_dump()
    )
