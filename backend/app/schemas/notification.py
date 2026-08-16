"""消息通知 Pydantic Schema（E1 消息通知中心）。"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    """通知列表项响应 Schema。"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    title: str
    content: str
    related_type: Optional[str] = None
    related_id: Optional[int] = None
    is_read: bool
    created_at: datetime


class UnreadCountOut(BaseModel):
    """未读数量响应 Schema。"""
    count: int


class NotificationListResponse(BaseModel):
    """通知分页列表响应 Schema。"""
    items: List[NotificationOut]
    total: int
    page: int
    page_size: int
