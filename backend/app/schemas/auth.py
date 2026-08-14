"""认证模块 Pydantic Schema — 请求校验 + 响应序列化。"""

from pydantic import BaseModel, ConfigDict, Field


# ---------- 请求 Schema ----------

class RegisterRequest(BaseModel):
    username: str = Field(
        ...,
        min_length=3,
        max_length=50,
        description="登录用户名，3-50 字符",
        examples=["zhangsan"],
    )
    password: str = Field(
        ...,
        min_length=6,
        max_length=128,
        description="明文密码，最少 6 字符",
        examples=["MyPass123"],
    )
    real_name: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="真实姓名（前端展示用）",
        examples=["张三"],
    )
    department: str | None = Field(
        default=None,
        max_length=100,
        description="所属部门（选填）",
    )
    phone: str | None = Field(
        default=None,
        max_length=20,
        description="联系电话（选填）",
    )
    email: str | None = Field(
        default=None,
        max_length=100,
        description="电子邮箱（选填）",
    )


class LoginRequest(BaseModel):
    username: str = Field(
        ...,
        min_length=3,
        max_length=50,
        description="登录用户名",
    )
    password: str = Field(
        ...,
        min_length=6,
        max_length=128,
        description="明文密码",
    )


# ---------- 响应 Schema ----------

class UserInfo(BaseModel):
    """用户基本信息（登录/注册/获取当前用户时返回）。"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    real_name: str
    role: str
    department: str | None = None
    phone: str | None = None
    email: str | None = None
    avatar_url: str | None = None


class TokenResponse(BaseModel):
    """登录/注册成功后的 Token 响应。"""
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # 秒数
    user: UserInfo


class MessageResponse(BaseModel):
    """通用消息响应（登出等简单操作）。"""
    message: str
