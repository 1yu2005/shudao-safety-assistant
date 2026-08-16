"""安全模块 — BCrypt 密码哈希 + JWT 签发与验证 + 登出黑名单键管理（F8/D2）。"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

# ---------- 密码上下文 ----------
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# ---------- 在线用户集合（Gauge 指标维护） ----------
ONLINE_USERS_KEY = "jwt:online"  # SET<user_id>：登录/刷新时加入，登出时移除

# ---------- 登出黑名单（F8） ----------
# 统一按键命名 jwt:blacklist:{jti}，与登录时签发、登出时撤销一一对应。
# 相比旧实现 blacklist:{完整token}（超长 key，且需在解码前才能构造），
# jti 短小稳定，且黑名单校验只依赖 JWT 自身载荷，不依赖 Redis 里冗余存 token。


def jwt_blacklist_key(jti: str) -> str:
    """构造登出黑名单 key：jwt:blacklist:{jti}。"""
    return f"jwt:blacklist:{jti}"


def hash_password(plain_password: str) -> str:
    """对明文密码进行 BCrypt 哈希。"""
    return pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """校验明文密码是否与 BCrypt 哈希匹配。"""
    return pwd_context.verify(plain_password, hashed_password)


def _base_payload(user_id: int, token_type: str) -> tuple[dict, str]:
    """构造 JWT payload 公共字段（sub/type/jti/iat），返回 (payload, jti)。"""
    jti = uuid4().hex
    now = datetime.now(timezone.utc)
    return {
        "sub": str(user_id),
        "type": token_type,
        "jti": jti,
        "iat": now,
    }, jti


def create_access_token(user_id: int) -> str:
    """
    签发 JWT Access Token（D2：短时效，默认 2 小时）。
    payload：sub(user_id) + type=access + jti + iat + exp。
    不包含密码或角色信息——角色通过 get_current_user 查库获取。
    """
    payload, _ = _base_payload(user_id, "access")
    payload["exp"] = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def create_refresh_token(user_id: int) -> tuple[str, str]:
    """
    签发 JWT Refresh Token（D2：长效，默认 7 天），仅用于 /auth/refresh 换取新 access。
    返回 (token, jti)；jti 供登出时精确撤销该 refresh token。
    """
    payload, jti = _base_payload(user_id, "refresh")
    payload["exp"] = datetime.now(timezone.utc) + timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )
    token = jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )
    return token, jti


def decode_access_token(token: str) -> dict | None:
    """
    解析 JWT Token（access 或 refresh 均能解码）。
    - 有效 Token：返回 payload dict
    - 过期/无效 Token：返回 None（不抛异常）
    """
    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError:
        return None
