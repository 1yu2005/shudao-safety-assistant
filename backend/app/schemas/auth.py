"""认证模块 Pydantic Schema — 请求校验 + 响应序列化。"""

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


# ---------- 双令牌（D2） ----------

class RefreshRequest(BaseModel):
    """刷新令牌请求（D2）：携带 refresh token 换取新的 access+refresh 对。"""
    refresh_token: str = Field(
        ...,
        min_length=16,
        max_length=2048,
        description="Refresh Token（登录/刷新时返回）",
    )


class LogoutRequest(BaseModel):
    """登出请求（D2）：可选携带 refresh_token，服务端一并撤销其活跃列表。"""
    refresh_token: str | None = Field(default=None, max_length=2048, description="Refresh Token（可选）")


# ---------- 忘记/重置密码（B2） ----------

class ForgotPasswordRequest(BaseModel):
    """忘记密码请求：通过用户名或邮箱定位账号。"""
    identifier: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="用户名或注册邮箱（任一即可）",
    )


class ResetPasswordRequest(BaseModel):
    """重置密码请求：携带邮件链接中的一次性 token 与新密码。"""
    token: str = Field(..., min_length=16, max_length=128, description="重置令牌（邮件/链接中获取）")
    new_password: str = Field(..., min_length=6, max_length=128, description="新密码")
    confirm_password: str = Field(..., min_length=6, max_length=128, description="确认新密码")

    @model_validator(mode="after")
    def _validate_passwords(self) -> "ResetPasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("两次输入的新密码不一致")
        return self


# ---------- 个人账号安全（B3/B4） ----------

class ChangePasswordRequest(BaseModel):
    """修改密码请求（B3）：验证旧密码后更新为新密码。"""
    old_password: str = Field(..., min_length=6, max_length=128, description="旧密码")
    new_password: str = Field(..., min_length=6, max_length=128, description="新密码")
    confirm_password: str = Field(..., min_length=6, max_length=128, description="确认新密码")

    @model_validator(mode="after")
    def _validate_passwords(self) -> "ChangePasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("两次输入的新密码不一致")
        if self.new_password == self.old_password:
            raise ValueError("新密码不能与旧密码相同")
        return self


class UpdateProfileRequest(BaseModel):
    """个人信息编辑请求（B4）：所有字段可选，仅更新显式传入的非敏感字段。

    username/role/is_active/password_hash 等敏感字段不在本 schema 中定义，
    即使前端误传也不会被更新。
    """
    real_name: str | None = Field(default=None, min_length=1, max_length=50, description="真实姓名")
    department: str | None = Field(default=None, max_length=100, description="所属部门")
    phone: str | None = Field(default=None, max_length=20, description="联系电话")
    email: str | None = Field(default=None, max_length=100, description="电子邮箱")
    avatar_url: str | None = Field(default=None, max_length=500, description="头像地址")


# ---------- 管理员（C1/C2/D9） ----------

class AdminUserUpdateRequest(BaseModel):
    """管理员编辑用户非敏感信息（C1）。禁止修改 username/role/is_active/password。"""
    real_name: str | None = Field(default=None, min_length=1, max_length=50, description="真实姓名")
    department: str | None = Field(default=None, max_length=100, description="所属部门")
    phone: str | None = Field(default=None, max_length=20, description="联系电话")
    email: str | None = Field(default=None, max_length=100, description="电子邮箱")
    avatar_url: str | None = Field(default=None, max_length=500, description="头像地址")


class AdminChangeRoleRequest(BaseModel):
    """管理员赋予/降级用户角色（C2，D3 敏感操作需二次校验）。"""
    role: str = Field(..., description="目标角色：employee/safety_officer/admin")
    verification_password: str = Field(
        ...,
        min_length=6,
        max_length=128,
        description="操作人登录密码（敏感操作二次校验，D3）",
    )

    @field_validator("role")
    @classmethod
    def role_valid(cls, v: str) -> str:
        if v not in ("employee", "safety_officer", "admin"):
            raise ValueError("role 必须是 employee、safety_officer 或 admin")
        return v


class DisableUserRequest(BaseModel):
    """管理员禁用账号请求（D3 敏感操作需二次校验）。"""
    verification_password: str = Field(
        ...,
        min_length=6,
        max_length=128,
        description="操作人登录密码（敏感操作二次校验，D3）",
    )


class RejectUserRequest(BaseModel):
    """管理员拒绝注册申请（D9）。"""
    reason: str | None = Field(default=None, max_length=200, description="拒绝原因（选填，写入审计）")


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
    """登录/注册/刷新成功后的 Token 响应（D2：access + refresh 双令牌）。"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # access 有效期（秒）
    user: UserInfo


class MessageResponse(BaseModel):
    """通用消息响应（登出等简单操作）。"""
    message: str
