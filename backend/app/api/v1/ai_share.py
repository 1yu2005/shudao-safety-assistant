"""
AI 对话分享 API — 单条 AI 回答的公开分享。

端点：
- POST   /api/v1/ai/share/{message_id}   创建分享（需登录，校验消息归属；重复分享复用未过期链接）
- GET    /api/v1/ai/share/{token}        公开查看分享内容（无需登录，过期返回 404）
- DELETE /api/v1/ai/share/{token}        取消分享（需登录，校验归属）

安全约定：
- 分享令牌为随机 32 位 URL 安全字符串，作为公开访问的唯一凭证
- 公开接口只暴露消息正文与来源，不暴露会话、用户等内部信息
- 越权访问他人消息/分享统一返回 404（不泄露存在性）
"""
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.response import BizException, success_response
from app.models.chat import ChatMessage, ChatShare
from app.models.user import User

router = APIRouter(prefix="/ai/share", tags=["AI分享"])

# 分享有效期（天）
SHARE_EXPIRE_DAYS = 7


@router.post("/{message_id}")
async def create_share(message_id: int, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_current_user)):
    """为某条 AI 回答创建分享链接；已存在未过期分享时直接复用。"""
    result = await db.execute(
        select(ChatMessage)
        .options(selectinload(ChatMessage.session))
        .where(ChatMessage.id == message_id))
    msg = result.scalar_one_or_none()
    if msg is None or msg.session.user_id != user.id:
        raise BizException(code=5002, message="消息不存在", http_status=404)
    if msg.role != "assistant":
        raise BizException(code=4001, message="仅 AI 回答可分享", http_status=400)

    now = datetime.now()
    result = await db.execute(
        select(ChatShare).where(ChatShare.message_id == message_id))
    existing = result.scalar_one_or_none()
    if existing and existing.expires_at > now:
        return success_response(data=_share_payload(existing))

    share = ChatShare(
        message_id=message_id,
        share_token=secrets.token_urlsafe(16)[:32],
        expires_at=now + timedelta(days=SHARE_EXPIRE_DAYS),
    )
    db.add(share)
    await db.commit()
    await db.refresh(share)
    return success_response(data=_share_payload(share))


@router.get("/{token}")
async def get_share(token: str, db: AsyncSession = Depends(get_db)):
    """公开查看分享内容（无需登录）。分享不存在或已过期返回 404。"""
    result = await db.execute(
        select(ChatShare)
        .options(selectinload(ChatShare.message))
        .where(ChatShare.share_token == token))
    share = result.scalar_one_or_none()
    if share is None or share.expires_at < datetime.now():
        raise BizException(code=5002, message="分享不存在或已过期", http_status=404)

    # 浏览次数 +1
    share.view_count += 1
    await db.commit()

    return success_response(data={
        "content": share.message.content,
        "sources": share.message.sources or [],
        "created_at": share.created_at,
        "expires_at": share.expires_at,
        "view_count": share.view_count,
    })


@router.delete("/{token}")
async def delete_share(token: str, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_current_user)):
    """取消分享（需登录，校验归属）。"""
    result = await db.execute(
        select(ChatShare)
        .options(selectinload(ChatShare.message).selectinload(ChatMessage.session))
        .where(ChatShare.share_token == token))
    share = result.scalar_one_or_none()
    if share is None or share.message.session.user_id != user.id:
        raise BizException(code=5002, message="分享不存在", http_status=404)
    await db.delete(share)
    await db.commit()
    return success_response(data={"deleted": True})


def _share_payload(share: ChatShare) -> dict:
    """分享创建/复用接口的返回载荷。"""
    return {
        "token": share.share_token,
        "url": f"/share/{share.share_token}",
        "expires_at": share.expires_at,
    }
