"""AI 对话数据模型 — ChatSession + ChatMessage 两张表。

- ChatSession（会话表）：一次连续对话的容器，归属用户
- ChatMessage（消息表）：单条问答记录，含角色、正文、来源（JSON）、点赞反馈
- 一个会话包含多条消息，会话删除时消息级联删除
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ChatSession(Base):
    """AI 会话表：一次连续对话的容器。
    类比：像聊天窗口，里面装着一来一回的多条消息。"""

    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True, comment="归属用户 ID"
    )
    title: Mapped[str] = mapped_column(
        String(100), default="新对话", nullable=False, comment="会话标题"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="最后活跃时间"
    )

    # 反向关系：删会话时级联删除其下所有消息
    # order_by 保证消息按主键（即发送顺序）正序返回，供 list_messages / regenerate 依赖顺序
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )


class ChatMessage(Base):
    """AI 消息表：单条问答记录，含角色、正文、来源、反馈。"""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True,
        comment="所属会话 ID",
    )
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="发送方：user / assistant"
    )
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="消息正文")
    feedback: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, comment="反馈：1=赞 / 0=踩 / null=未评"
    )
    sources: Mapped[Optional[list]] = mapped_column(
        JSON, nullable=True, comment="引用来源（条文/文档片段）"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="发送时间"
    )

    session: Mapped["ChatSession"] = relationship(back_populates="messages")
