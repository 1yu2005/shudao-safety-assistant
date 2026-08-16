"""
API 限流（D6）— 基于 Redis 的固定窗口计数器依赖。

用法：在端点参数中声明 `_ = Depends(rate_limiter("login", RATE_LIMIT_LOGIN_MAX))`。
- 按 scope 隔离（不同端点互不影响）；
- 鉴权端点（如 /auth/login）按 IP 限流；其余按「用户 ID + IP」组合限流
  （用户无 token 时降级为纯 IP）；
- 命中限制返回 429，前端 request.ts 已兜底「操作过于频繁」提示。
"""
from fastapi import Depends, Request

from app.core.config import settings
from app.core.redis import get_redis
from app.core.response import BizException
from app.core.security import decode_access_token


def _extract_ip(request: Request) -> str:
    """从请求中提取客户端 IP（无 client 时兜底 unknown）。"""
    return request.client.host if request.client else "unknown"


def _extract_user_id(request: Request) -> str | None:
    """从 Authorization 头解析用户 ID（仅用于限流维度，鉴权仍由 get_current_user 负责）。"""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    payload = decode_access_token(auth[7:])
    if not payload:
        return None
    sub = payload.get("sub")
    return sub if sub else None


def rate_limiter(scope: str, max_requests: int):
    """限流依赖工厂：scope 为限流命名空间，max_requests 为窗口内上限。

    窗口时长取 settings.RATE_LIMIT_WINDOW_SECONDS（默认 60 秒）。
    """
    async def _check(request: Request) -> None:
        redis = get_redis()
        # 鉴权端点按 IP 限流，其余按 用户ID+IP 组合限流（未登录退化为纯 IP）
        if scope == "login":
            key = _extract_ip(request)
        else:
            user_id = _extract_user_id(request)
            key = f"{user_id}:{_extract_ip(request)}" if user_id else _extract_ip(request)

        redis_key = f"rate_limit:{scope}:{key}"
        window = settings.RATE_LIMIT_WINDOW_SECONDS

        # INCR 后按需设置过期（首次请求设置 TTL，滑动效果由后续 TTL 自然延续）
        count = await redis.incr(redis_key)
        if count == 1:
            await redis.expire(redis_key, window)

        if count > max_requests:
            raise BizException(
                code=1005,
                message="操作过于频繁，请稍后再试",
                http_status=429,
            )

    return _check
