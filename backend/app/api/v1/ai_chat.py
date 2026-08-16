"""
AI 对话 SSE 流式 API 与反馈 API。

端点：
- POST /api/v1/ai/chat/{session_id}       发起对话，SSE 流式返回（token/done/error 事件）
- POST /api/v1/ai/feedback/{message_id}   消息点赞/点踩（feedback=1/0）

SSE 协议：
- event: token → data: {"content": "..."}
- event: done  → data: {"message_id": N, "sources": [...]}
- event: error → data: {"message": "..."}

安全约定：
- 会话/消息归属校验，越权返回 404（不泄露存在性）
"""
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import rate_limiter
from app.core.response import BizException, success_response
from app.models.chat import ChatMessage, ChatSession
from app.models.user import User
from app.rag.retriever import retriever
from app.schemas.chat import ChatMessageIn, FeedbackIn
from app.services.chat_service import DISCLAIMER, build_messages, stream_chat

router = APIRouter(prefix="/ai", tags=["AI对话"])


def _sse(event: str, payload: dict) -> str:
    """把一条事件序列化为 SSE 帧：event 行 + data 行 + 空行。"""
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/chat/{session_id}", summary="发起对话（SSE 流式，D6 限流）")
async def chat(session_id: int, body: ChatMessageIn, db: AsyncSession = Depends(get_db),
               user: User = Depends(get_current_user),
               _: None = Depends(rate_limiter("chat", settings.RATE_LIMIT_CHAT_MAX))):
    """发起对话，SSE 流式返回。"""
    # 懒加载关系在异步下会报 MissingGreenlet，需 selectinload 预加载 messages
    result = await db.execute(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == session_id))
    session = result.scalar_one_or_none()
    if session is None or session.user_id != user.id:
        raise BizException(code=5001, message="会话不存在", http_status=404)

    user_content = body.message

    # 历史消息（最近 5 轮，4.8 内部再压缩）
    history = [{"role": m.role, "content": m.content} for m in session.messages]

    # 检索：从知识库召回相关片段（重活在进入流式前完成，避免阻塞事件循环）
    # F1：检索失败不阻断对话——降级为基础问答（纯 LLM），sources 为空供前端提示
    retrieved = []
    if settings.RAG_FALLBACK_ENABLED:
        try:
            retrieved = retriever.retrieve(user_content, top_k=settings.RAG_TOP_K)
        except Exception as e:
            logger.warning("RAG 检索失败，降级为基础问答: {}", e)
    else:
        logger.warning("RAG 检索已按配置禁用（RAG_FALLBACK_ENABLED=False）")

    # 组装 messages（System + 历史 + 资料）
    messages = build_messages(history, user_content, retrieved)

    async def generate():
        """SSE 生成器：先存用户消息，再流式产出 assistant 回复。"""
        try:
            # 1. 落库用户消息
            user_msg = ChatMessage(session_id=session.id, role="user", content=user_content)
            db.add(user_msg)
            await db.commit()

            # 2. 流式产出 token
            collected = []
            async for token in stream_chat(messages, user_id=user.id):
                collected.append(token)
                yield _sse("token", {"content": token})

            # 3. 流式结束后追加免责声明（H3），前端可见、随原文一并追溯
            full_answer = "".join(collected)
            yield _sse("token", {"content": DISCLAIMER})

            # 4. 落库 assistant 消息，携带来源与免责声明
            sources = [d.get("metadata", {}) for d in retrieved]
            asst_msg = ChatMessage(session_id=session.id, role="assistant",
                                   content=full_answer + DISCLAIMER, sources=sources)
            db.add(asst_msg)
            await db.commit()
            await db.refresh(asst_msg)

            yield _sse("done", {"message_id": asst_msg.id, "sources": sources})
        except Exception:
            # D8：SSE error 事件只下发可行动提示，不泄露内部错误细节（日志保留完整堆栈）
            logger.exception("AI 对话流式生成失败 session_id={}", session.id)
            yield _sse("error", {"message": "AI 服务暂时不可用，请稍后重试"})

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.post("/feedback/{message_id}")
async def feedback(message_id: int, body: FeedbackIn, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """消息点赞/点踩（feedback=1 赞，0 踩）。"""
    # selectinload 预加载 session，供归属校验
    result = await db.execute(
        select(ChatMessage)
        .options(selectinload(ChatMessage.session))
        .where(ChatMessage.id == message_id))
    msg = result.scalar_one_or_none()
    if msg is None:
        raise BizException(code=5002, message="消息不存在", http_status=404)

    # 校验消息归属（通过会话归属链）
    if msg.session.user_id != user.id:
        raise BizException(code=5002, message="消息不存在", http_status=404)

    # FeedbackIn.feedback 已约束 ge=0 le=1，无需重复校验
    msg.feedback = body.feedback
    await db.commit()
    return success_response(data={"message_id": message_id, "feedback": body.feedback})