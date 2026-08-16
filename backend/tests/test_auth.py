"""认证模块单元测试（G3）：密码哈希 / JWT 签发与校验 / 登录·注册·改密 schema 校验。

依赖 jose + passlib + pydantic_settings（requirements-dev.txt / 运行时依赖），
本地开发环境缺依赖时整组 skip（pytest.importorskip），Docker/CI 环境完整运行。
"""
import pytest

for _mod in ("jose", "passlib", "pydantic_settings"):
    pytest.importorskip(_mod)

from datetime import datetime, timedelta, timezone

from jose import jwt as jose_jwt
from pydantic import ValidationError

from app.core.config import settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
)

# ---------- 密码哈希 ----------

def test_hash_verify_roundtrip():
    hashed = hash_password("admin123")
    assert verify_password("admin123", hashed)
    assert not verify_password("wrongpass", hashed)


def test_hash_is_salted():
    # BCrypt 自动加盐：同一明文两次哈希不同，不能直接比对存储值
    assert hash_password("admin123") != hash_password("admin123")


# ---------- JWT ----------

def test_token_roundtrip():
    token = create_access_token(42)
    payload = decode_access_token(token)
    assert payload is not None
    assert payload["sub"] == "42"


def test_token_tampered():
    token = create_access_token(1)
    # 篡改 sub 会使签名失效 → decode 返回 None
    tampered = token[:-4] + "abcd"
    assert decode_access_token(tampered) is None


def test_token_expired():
    # 手工签发一个已过期的 token，decode 必须返回 None（不抛异常）
    expired = jose_jwt.encode(
        {"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(hours=1)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert decode_access_token(expired) is None


def test_token_garbage():
    assert decode_access_token("not-a-jwt") is None


# ---------- 登录请求 ----------

def test_login_valid():
    req = LoginRequest(username="zhangsan", password="admin123")
    assert req.username == "zhangsan"


def test_login_password_too_short():
    with pytest.raises(ValidationError):
        LoginRequest(username="zhangsan", password="123")


def test_login_username_too_short():
    with pytest.raises(ValidationError):
        LoginRequest(username="ab", password="admin123")


# ---------- 注册请求 ----------

def test_register_valid():
    req = RegisterRequest(
        username="newuser", password="admin123", real_name="新用户"
    )
    assert not hasattr(req, "role")  # schema 不接受 role，越权字段被拦截（role 由服务端硬编码）


def test_register_missing_real_name():
    with pytest.raises(ValidationError):
        RegisterRequest(username="newuser", password="admin123")


# ---------- 修改密码（B3 schema 校验） ----------

def test_change_password_valid():
    req = ChangePasswordRequest(
        old_password="oldpass1", new_password="newpass2", confirm_password="newpass2"
    )
    assert req.new_password == "newpass2"


def test_change_password_confirm_mismatch():
    with pytest.raises(ValidationError):
        ChangePasswordRequest(
            old_password="oldpass1", new_password="newpass2", confirm_password="newpass3"
        )


def test_change_password_same_as_old():
    with pytest.raises(ValidationError):
        ChangePasswordRequest(
            old_password="samepass", new_password="samepass", confirm_password="samepass"
        )
