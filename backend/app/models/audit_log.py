"""敏感操作审计日志模型（D4）。

记录敏感操作（角色变更/启停/改密/注册审批等）的操作人、时间、资源、
变更详情与来源信息，供管理员审计追溯。写入与业务操作同事务提交，
保证「操作必有痕迹」。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class AuditLog(Base):
    """审计日志表：一条敏感操作记录。"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True, comment="操作人 ID"
    )
    action_type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True,
        comment="操作类型：user_role_change/user_disable/user_enable/password_change/user_approve/user_reject",
    )
    target_type: Mapped[str] = mapped_column(
        String(50), nullable=False, comment="目标资源类型：user/..."
    )
    target_id: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, comment="目标资源 ID"
    )
    details: Mapped[Optional[dict]] = mapped_column(
        JSON, nullable=True, comment="操作详情（旧值/新值等，不含密码明文/哈希）"
    )
    ip_address: Mapped[Optional[str]] = mapped_column(
        String(45), nullable=True, comment="操作来源 IP"
    )
    user_agent: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True, comment="User-Agent"
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), index=True, comment="操作时间"
    )

    # 关系：操作人（仅用于查询时联表取姓名展示）；
    # 表内仅一个外键指向 users.id，SQLAlchemy 自动推断 join，无需显式 foreign_keys
    operator = relationship("User")
