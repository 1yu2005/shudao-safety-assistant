"""安全模块 — BCrypt 密码哈希 + JWT 签发与验证。"""

from datetime import datetime, timedelta, timezone

from jose import JWTError, ExpiredSignatureError, jwt
from passlib.context import CryptContext

from app.core.config import settings

# ---------- 密码上下文 ----------
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain_password: str) -> str:
    """对明文密码进行 BCrypt 哈希。"""
    return pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """校验明文密码是否与 BCrypt 哈希匹配。"""
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(user_id: int) -> str:
    """
    签发 JWT Access Token。
    payload 仅包含 sub(user_id) + exp(过期时间)，
    不包含密码或角色信息——角色通过 get_current_user 查库获取。
    """
    expire = datetime.now(timezone.utc) + timedelta(
        hours=settings.JWT_EXPIRE_HOURS
    )
    payload = {
        "sub": str(user_id),
        "exp": expire,
    }
    return jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def decode_access_token(token: str) -> dict | None:
    """
    解析 JWT Token。
    - 有效 Token：返回 payload dict
    - 过期 Token：返回 None（不抛异常）
    - 无效 Token：返回 None
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        return payload
    except (JWTError, ExpiredSignatureError):
        return None
