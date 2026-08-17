"""
AI 会话管理 API — 创建、列表、消息查看、重命名、删除。

端点（全部需登录态，{session_id} 操作校验归属）：
- POST   /api/v1/ai/sessions                    创建新会话
- GET    /api/v1/ai/sessions                    会话列表（最近活跃在前）
- GET    /api/v1/ai/sessions/{id}/messages      查看会话全部消息
- PATCH  /api/v1/ai/sessions/{id}               重命名会话标题
- DELETE /api/v1/ai/sessions/{id}               删除会话（级联删消息）

安全约定：越权访问他人会话统一返回 404（不泄露会话存在性）。
"""
from fastapi import APIRouter, Depends
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.response import BizException, success_response
from app.models.chat import ChatSession
from app.models.user import User
from app.schemas.chat import MessageOut, RenameSessionIn, SessionListItem, SessionOut

router = APIRouter(prefix="/ai/sessions", tags=["AI会话"])


async def _get_owned_session(session_id: int, user: User, db: AsyncSession) -> ChatSession:
    """按 ID 取会话并校验归属，越权直接 404（不暴露会话存在性）。

    通过 selectinload 预加载 messages：SessionOut 序列化会访问该关系，
    异步下懒加载会触发 MissingGreenlet。
    """
    result = await db.execute(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == session_id))
    s = result.scalar_one_or_none()
    if s is None or s.user_id != user.id:
        raise BizException(code=5001, message="会话不存在", http_status=404)
    return s


@router.post("", status_code=201)
async def create_session(db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """创建新会话，标题默认「新对话」。"""
    try:
        s = ChatSession(user_id=user.id, title="新对话")
        db.add(s)
        await db.commit()
        # 重新查询并 selectinload 预加载 messages：新对象 INSERT+commit 后，
        # server_default 列（created_at/updated_at）与 messages 关系均处于未加载状态，
        # Pydantic 同步序列化访问会触发异步懒加载 → MissingGreenlet（500）
        result = await db.execute(
            select(ChatSession)
            .options(selectinload(ChatSession.messages))
            .where(ChatSession.id == s.id))
        s = result.scalar_one()
        return success_response(data=SessionOut.model_validate(s).model_dump())
    except Exception as e:
        # 记录详细错误堆栈，供排障定位（D8：用户侧只看到统一 500 提示，不泄露内部细节）
        logger.exception("创建会话失败 session_id=None, user_id={}", user.id)
        # 重新抛出，交由全局异常处理器返回统一 500 响应
        raise


@router.get("")
async def list_sessions(db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """查询当前用户的会话列表，按最后活跃时间降序（精简字段，不含消息）。"""
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .order_by(ChatSession.updated_at.desc())     # 最近活跃在前
    )
    result = await db.execute(stmt)
    sessions = result.scalars().all()
    return success_response(data=[SessionListItem.model_validate(s).model_dump() for s in sessions])


@router.get("/{session_id}/messages")
async def list_messages(session_id: int, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """查看某会话全部消息（按创建时间正序，即主键序）。"""
    # 一次查询同时完成 selectinload 预加载与归属校验（异步下懒加载会触发 MissingGreenlet）
    result = await db.execute(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == session_id))
    session = result.scalar_one_or_none()
    if session is None or session.user_id != user.id:
        raise BizException(code=5001, message="会话不存在", http_status=404)
    return success_response(data=[MessageOut.model_validate(m).model_dump() for m in session.messages])


@router.patch("/{session_id}")
async def rename_session(session_id: int, body: RenameSessionIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """重命名会话标题，空标题返回 422。"""
    s = await _get_owned_session(session_id, user, db)
    s.title = body.title
    await db.commit()
    # commit 后重新查询（含 selectinload messages），保持所有字段处于已加载状态，
    # 避免 SessionOut 同步序列化触发异步懒加载 → MissingGreenlet
    result = await db.execute(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == s.id))
    s = result.scalar_one()
    return success_response(data=SessionOut.model_validate(s).model_dump())


@router.delete("/{session_id}")
async def delete_session(session_id: int, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """删除会话（级联删除其下所有消息）。"""
    s = await _get_owned_session(session_id, user, db)
    await db.delete(s)                                    # cascade 自动删消息
    await db.commit()
    return success_response(data={"deleted": True})
