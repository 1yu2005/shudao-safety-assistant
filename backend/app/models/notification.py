"""消息通知模型（E1 消息通知中心）。

由业务事件（隐患派单/整改/验收、注册审批等）写入，供用户在
个人中心 / 顶栏铃铛查看。is_read 仅做已读标记，不做已读回执等复杂语义。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Notification(Base):
    """站内消息：一条通知记录。"""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True, comment="接收人 ID"
    )
    type: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="通知类型：hazard_assign/hazard_rectify/hazard_review/register_approve/system"
    )
    title: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="通知标题"
    )
    content: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="通知正文"
    )
    related_type: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, comment="关联资源类型：hazard/user/..."
    )
    related_id: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, comment="关联资源 ID"
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True, comment="是否已读"
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), index=True, comment="创建时间"
    )

    # 接收人（与 User.notifications 双向关联；仅用于联表取姓名）
    user = relationship("User", back_populates="notifications")

    def __repr__(self) -> str:
        return f"<Notification(id={self.id}, user_id={self.user_id}, type={self.type!r})>"
