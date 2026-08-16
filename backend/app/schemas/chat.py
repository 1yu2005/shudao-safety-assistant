"""
AI 对话 Pydantic Schema 定义。

包含：
- 请求 Schema：MessageCreate
- 响应 Schema：SessionListItem / SessionOut / MessageOut

所有响应 Schema 使用 model_config = {"from_attributes": True}，
支持从 SQLAlchemy ORM 对象直接序列化。
"""
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class MessageCreate(BaseModel):
    """发送消息请求 Schema（assistant 消息由服务端构造，无需前端传）。"""
    content: str = Field(..., min_length=1, max_length=8000, description="消息正文")
    sources: Optional[List[Dict[str, Any]]] = Field(
        None, description="引用来源（条文/文档片段），用户消息通常不带"
    )

    @field_validator("content")
    @classmethod
    def content_strip(cls, v: str) -> str:
        return v.strip()


class MessageOut(BaseModel):
    """单条消息响应 Schema。"""
    id: int
    session_id: int
    role: str  # user / assistant
    content: str
    feedback: Optional[int]  # 1=赞 / 0=踩 / null=未评
    sources: Optional[List[Dict[str, Any]]]  # 引用来源 JSON
    created_at: datetime

    model_config = {"from_attributes": True}


class RenameSessionIn(BaseModel):
    """重命名会话请求 Schema。"""
    title: str = Field(..., min_length=1, max_length=100, description="新标题")

    @field_validator("title")
    @classmethod
    def title_strip(cls, v: str) -> str:
        return v.strip()


class ChatMessageIn(BaseModel):
    """发送对话消息请求 Schema。"""
    message: str = Field(..., min_length=1, max_length=8000, description="用户消息")

    @field_validator("message")
    @classmethod
    def message_strip(cls, v: str) -> str:
        return v.strip()


class RegenerateIn(BaseModel):
    """重新生成请求 Schema：指定要重生成的 assistant 消息 ID。"""
    message_id: int = Field(..., gt=0, description="要重新生成的 assistant 消息 ID")


class FeedbackIn(BaseModel):
    """消息反馈请求 Schema（1=赞，0=踩）。"""
    feedback: int = Field(..., ge=0, le=1, description="1=赞，0=踩")


class SessionListItem(BaseModel):
    """会话列表项（精简版）响应 Schema，不含 messages 避免无谓关联查询。"""
    id: int
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SessionOut(BaseModel):
    """会话详情响应 Schema（含消息列表）。"""
    id: int
    user_id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: List[MessageOut] = []

    model_config = {"from_attributes": True}
