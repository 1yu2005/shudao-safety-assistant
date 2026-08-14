"""依赖注入 — get_current_user（JWT 解析 + 黑名单 + 查库 + 状态校验）+ require_role。"""

from typing import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis import get_redis
from app.core.response import BizException
from app.core.security import decode_access_token
from app.models.user import User

security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """从请求头解析 JWT → 查库 → 返回当前登录用户。

    完整安全校验链：
    ① 提取 Authorization: Bearer <token>（缺失 → 401）
    ② decode_access_token(token)（无效/过期 → 401）
    ③ 提取 payload["sub"] 即 user_id
    ④ Redis 黑名单检查（Token 是否已登出 → 401）
    ⑤ select(User).where(User.id == user_id)（用户不存在 → 401）
    ⑥ 检查 user.is_active（禁用 → 403）
    """

    # ① 提取 Token
    if credentials is None:
        raise BizException(code=1002, message="未授权", http_status=401)
    token = credentials.credentials

    # ② 解码 JWT
    payload = decode_access_token(token)
    if payload is None:
        raise BizException(code=1002, message="未授权", http_status=401)

    # ③ 提取 user_id（sub 被篡改为非数字时返回 401 而非 500）
    user_id_str = payload.get("sub")
    if user_id_str is None:
        raise BizException(code=1002, message="未授权", http_status=401)
    try:
        user_id = int(user_id_str)
    except (ValueError, TypeError):
        raise BizException(code=1002, message="未授权", http_status=401)

    # ④ Redis 黑名单检查
    redis = get_redis()
    is_blacklisted = await redis.exists(f"blacklist:{token}")
    if is_blacklisted:
        raise BizException(code=1002, message="未授权", http_status=401)

    # ⑤ 查库
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise BizException(code=1002, message="未授权", http_status=401)

    # ⑥ 检查是否被禁用
    if not user.is_active:
        raise BizException(code=1003, message="账号已被禁用", http_status=403)

    return user


def require_role(role: str) -> Callable:
    """角色权限校验依赖工厂。用法：Depends(require_role("admin"))。

    先执行 get_current_user 获取当前用户，再校验其角色是否匹配。
    角色不匹配返回 403。
    """
    async def _check(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role != role:
            raise BizException(
                code=1003,
                message=f"需要 {role} 角色权限",
                http_status=403,
            )
        return current_user
    return _check
