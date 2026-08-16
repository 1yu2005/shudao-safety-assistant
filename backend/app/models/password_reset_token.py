"""密码重置令牌模型（B2 忘记/重置密码）。

忘记密码时签发一次性 token：令牌仅以 SHA-256 摘要入库（不存明文），
有效期由 expires_at 控制，使用后标记 used 防止重放。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, ForeignKey, func, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PasswordResetToken(Base):
    """密码重置令牌表：一次签发、一次使用、限时有效。"""

    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True, comment="申请重置的用户 ID"
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True,
        comment="令牌 SHA-256 摘要（不存明文，防库泄露后重放）",
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="过期时间（签发时间 + TTL）"
    )
    used: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="是否已使用（一次性）"
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="签发时间"
    )

    def __repr__(self) -> str:
        return f"<PasswordResetToken(id={self.id}, user_id={self.user_id}, used={self.used})>"
