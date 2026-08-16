"""认证 API — 注册 / 登录 / 登出 / 获取当前用户 / 修改密码 / 编辑个人信息 / 忘记重置密码。"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from loguru import logger
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.metrics import online_users_gauge
from app.core.rate_limit import rate_limiter
from app.core.redis import get_redis
from app.core.response import BizException, success_response
from app.core.security import (
    ONLINE_USERS_KEY,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    hash_password,
    jwt_blacklist_key,
    verify_password,
)
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserInfo,
)
from app.services.audit_service import record_audit

router = APIRouter()


def _refresh_set_key(user_id: int) -> str:
    """当前用户活跃 refresh token 集合 key（D2：登出/刷新时精确撤销）。"""
    return f"jwt:refresh:{user_id}"


async def _issue_token_pair(user_id: int, db: AsyncSession) -> dict:
    """签发 access+refresh 双令牌，并维护活跃状态（在线集合 + refresh 集合）。"""
    access_token = create_access_token(user_id)
    refresh_token, refresh_jti = create_refresh_token(user_id)
    refresh_ttl = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400

    redis = get_redis()
    pipe = redis.pipeline()
    pipe.sadd(_refresh_set_key(user_id), refresh_jti)
    pipe.expire(_refresh_set_key(user_id), refresh_ttl)
    pipe.sadd(ONLINE_USERS_KEY, str(user_id))
    pipe.expire(ONLINE_USERS_KEY, refresh_ttl)
    await pipe.execute()

    # F3：同步在线用户数指标（登录/刷新时更新）
    online_users_gauge.set(await redis.scard(ONLINE_USERS_KEY))

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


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

    # 4. 关闭审批：保持原「注册即登录」行为（D2：签发双令牌）
    tokens = await _issue_token_pair(user.id, db)
    return success_response(
        data={
            **tokens,
            "user": UserInfo.model_validate(user).model_dump(),
        }
    )


@router.post("/login", summary="用户登录（D1 失败锁定 / D6 限流）")
async def login(
    req: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(rate_limiter("login", settings.RATE_LIMIT_LOGIN_MAX)),
):
    """登录。D1：连续失败达到阈值后按「用户名+IP」临时锁定，防暴力破解。
    D6：按 IP 限流，超出窗口内上限返回 429。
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

    # 8. 签发双令牌（D2：access 短时 + refresh 长时，refresh 入活跃集合）
    tokens = await _issue_token_pair(user.id, db)

    return success_response(
        data={
            **tokens,
            "user": UserInfo.model_validate(user).model_dump(),
        }
    )


@router.post("/refresh", summary="刷新令牌（D2）")
async def refresh(
    req: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """用 refresh token 换取新的 access+refresh 对（轮换机制）。

    - 校验：type=refresh、jti 仍在活跃集合、用户存在且启用
    - 成功后旧 refresh 从活跃集合移除（一次性），签发新对
    """
    payload = decode_access_token(req.refresh_token)
    if payload is None or payload.get("type") != "refresh":
        raise BizException(code=1002, message="刷新令牌无效或已过期", http_status=401)

    user_id_str = payload.get("sub")
    jti = payload.get("jti")
    if user_id_str is None or not jti:
        raise BizException(code=1002, message="刷新令牌无效或已过期", http_status=401)
    try:
        user_id = int(user_id_str)
    except (ValueError, TypeError):
        raise BizException(code=1002, message="刷新令牌无效或已过期", http_status=401)

    redis = get_redis()
    # jti 必须仍在该用户的活跃 refresh 集合中（登出会删除整个集合 → 立即失效）
    active = await redis.sismember(_refresh_set_key(user_id), jti)
    if not active:
        raise BizException(code=1002, message="刷新令牌无效或已过期", http_status=401)

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or user.approval_status != "approved":
        raise BizException(code=1003, message="账号不可用，请联系管理员", http_status=403)

    # 轮换：移除旧 jti，签发新对
    await redis.srem(_refresh_set_key(user_id), jti)
    tokens = await _issue_token_pair(user.id, db)
    return success_response(
        data={
            **tokens,
            "user": UserInfo.model_validate(user).model_dump(),
        }
    )


@router.post("/logout")
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    # F8/D2：撤销 access（按 jti 拉黑到其自然过期）+ 撤销该用户全部 refresh + 移出在线集合
    auth_header = request.headers.get("Authorization", "")
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise BizException(code=1002, message="未授权", http_status=401)
    redis = get_redis()

    # 1. access token 拉黑（TTL = 剩余有效期，防重放）
    payload = decode_access_token(token)
    if payload:
        jti = payload.get("jti")
        exp_timestamp = payload.get("exp", 0)
        now = datetime.now(timezone.utc).timestamp()
        remaining = int(exp_timestamp - now)
        if jti and remaining > 0:
            await redis.setex(jwt_blacklist_key(jti), remaining, "1")

    # 2. 撤销该用户全部活跃 refresh（D2：登出即全部失效，不依赖前端是否回传）
    refresh_key = _refresh_set_key(current_user.id)
    await redis.delete(refresh_key)

    # 3. 移出在线集合并同步指标（无条件更新，避免 refresh 集合已过期时指标虚高）
    await redis.srem(ONLINE_USERS_KEY, str(current_user.id))
    online_users_gauge.set(await redis.scard(ONLINE_USERS_KEY))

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


@router.post("/forgot-password", summary="忘记密码：申请重置令牌（B2）")
async def forgot_password(
    req: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(rate_limiter("forgot_password", settings.RATE_LIMIT_LOGIN_MAX)),
):
    """通过用户名或邮箱申请重置密码。

    - 无论账号是否存在均返回「已发送」类提示，避免枚举有效账号（与登录错误口径一致）；
    - 项目暂无邮件通道：生成一次性 token 后直接回传 reset_link（演示/内网可用），
      接入邮件网关后应改为仅发送邮件、不回传链接；
    - token 仅以 SHA-256 摘要入库，30 分钟有效、一次性使用。
    """
    identifier = req.identifier.strip()
    result = await db.execute(
        select(User).where(or_(User.username == identifier, User.email == identifier))
    )
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        # 账号不存在/已禁用也返回同样提示（防枚举）
        return success_response(
            data=None,
            message="若账号存在，重置链接已生成（演示环境同时返回 reset_link）",
        )

    # 生成一次性 token（明文仅存在于响应中，库中只存摘要）
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    expires_at = datetime.utcnow() + timedelta(
        minutes=settings.PASSWORD_RESET_TTL_MINUTES
    )
    db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
    await db.commit()

    reset_link = (
        f"{settings.APP_BASE_URL.rstrip('/')}/reset-password?token={token}"
    )
    logger.info("密码重置令牌已生成 user_id={}（有效期 {} 分钟）", user.id, settings.PASSWORD_RESET_TTL_MINUTES)
    return success_response(
        data={"reset_link": reset_link},
        message="若账号存在，重置链接已生成（演示环境直接返回，正式环境改为邮件发送）",
    )


@router.post("/reset-password", summary="重置密码（B2）")
async def reset_password(
    req: ResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """使用一次性 token 重置密码：校验有效期与未使用，成功后标记 used 并写审计。"""
    token_hash = hashlib.sha256(req.token.encode()).hexdigest()
    result = await db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
    )
    record = result.scalar_one_or_none()

    # 令牌无效 / 已使用 / 已过期统一提示，不泄露具体原因
    now = datetime.utcnow()
    if record is None or record.used or record.expires_at < now:
        raise BizException(
            code=1010,
            message="重置链接无效或已过期，请重新申请",
            http_status=400,
        )

    user_result = await db.execute(select(User).where(User.id == record.user_id))
    user = user_result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise BizException(
            code=1010,
            message="重置链接无效或已过期，请重新申请",
            http_status=400,
        )

    # 更新密码并作废令牌（一次性）
    user.password_hash = hash_password(req.new_password)
    record.used = True
    await record_audit(
        db,
        user_id=user.id,
        action_type="password_reset",
        target_type="user",
        target_id=user.id,
        details={"reset": True},
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent", ""),
    )
    await db.commit()
    return success_response(message="密码重置成功，请使用新密码登录")
