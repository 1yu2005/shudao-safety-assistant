"""消息通知 API（E1 消息通知中心）。

前缀 /api/v1/notifications（main.py 中 include_router 注册）。
全部端点需登录，仅返回当前用户自己的通知（user_id 由 JWT 决定，不可越权）。
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.response import BizException, success_response
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import NotificationListResponse, NotificationOut

router = APIRouter()


@router.get("", summary="通知列表（分页）")
async def list_notifications(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=50, description="每页数量"),
    unread_only: bool = Query(False, description="仅查未读"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """当前用户的通知分页列表（时间倒序，最新在前）。"""
    filters = [Notification.user_id == current_user.id]
    if unread_only:
        filters.append(Notification.is_read.is_(False))

    count_stmt = select(func.count(Notification.id)).where(*filters)
    total = (await db.execute(count_stmt)).scalar() or 0

    result = await db.execute(
        select(Notification)
        .where(*filters)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = result.scalars().all()

    return success_response(
        data=NotificationListResponse(
            items=[NotificationOut.model_validate(n) for n in items],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.get("/unread-count", summary="未读通知数量")
async def unread_count(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """返回未读数，供顶栏铃铛展示小红点。"""
    count_stmt = select(func.count(Notification.id)).where(
        Notification.user_id == current_user.id,
        Notification.is_read.is_(False),
    )
    count = (await db.execute(count_stmt)).scalar() or 0
    return success_response(data={"count": count})


@router.put("/{notification_id}/read", summary="标记单条已读")
async def mark_read(
    notification_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """仅可标记属于自己的通知；越权统一 404。"""
    result = await db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    notification = result.scalar_one_or_none()
    if notification is None:
        raise BizException(code=2001, message="通知不存在", http_status=404)

    notification.is_read = True
    await db.commit()
    return success_response(message="已标记已读")


@router.put("/read-all", summary="全部标记已读")
async def mark_all_read(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """一次性将当前用户全部未读通知置为已读。"""
    await db.execute(
        Notification.__table__.update()
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    await db.commit()
    return success_response(message="已全部标记已读")


@router.delete("/{notification_id}", summary="删除单条通知")
async def delete_notification(
    notification_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """仅可删除属于自己的通知；越权统一 404。"""
    result = await db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    notification = result.scalar_one_or_none()
    if notification is None:
        raise BizException(code=2001, message="通知不存在", http_status=404)

    await db.delete(notification)
    await db.commit()
    return success_response(message="已删除通知")


@router.delete("", summary="清空全部通知")
async def delete_all_notifications(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """删除当前用户全部通知（已读+未读）。"""
    await db.execute(
        Notification.__table__.delete().where(Notification.user_id == current_user.id)
    )
    await db.commit()
    return success_response(message="已清空全部通知")
