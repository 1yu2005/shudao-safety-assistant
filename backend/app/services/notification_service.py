"""消息通知写入服务（E1 消息通知中心）。

业务事件（派单/整改/验收/审批等）在各自 Service 的事务内调用 notify_user
写入站内消息，与业务操作同事务提交，保证「事件必有通知」。
"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification


async def notify_user(
    db: AsyncSession,
    user_id: int,
    type: str,
    title: str,
    content: str,
    related_type: str | None = None,
    related_id: int | None = None,
) -> None:
    """写入一条站内通知。调用方负责在合适时机 commit（与业务同事务）。"""
    db.add(
        Notification(
            user_id=user_id,
            type=type,
            title=title,
            content=content,
            related_type=related_type,
            related_id=related_id,
            is_read=False,
        )
    )
