"""
AI 对话 SSE 流式 API 与反馈 API。

端点：
- POST /api/v1/ai/chat/{session_id}       发起对话，SSE 流式返回（token/done/error 事件）
- POST /api/v1/ai/chat/{session_id}/regenerate  重新生成（删除旧问答对后流式重生成）
- POST /api/v1/ai/feedback/{message_id}   消息点赞/点踩（feedback=1/0）
- DELETE /api/v1/ai/messages/{message_id}  删除消息及其之后所有消息（编辑用户消息用）

SSE 协议：
- event: token → data: {"content": "..."}
- event: done  → data: {"message_id": N, "sources": [...]}
- event: error → data: {"message": "..."}

安全约定：
- 会话/消息归属校验，越权返回 404（不泄露存在性）
"""
import json
import os

from fastapi import APIRouter, Depends, Query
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
from app.rag.knowledge_loader import KB_DIR, extract_document_text
from app.rag.retriever import retriever
from app.schemas.chat import ChatMessageIn, FeedbackIn, RegenerateIn
from app.services.chat_service import DISCLAIMER, build_messages, stream_chat

router = APIRouter(prefix="/ai", tags=["AI对话"])


def _sse(event: str, payload: dict) -> str:
    """把一条事件序列化为 SSE 帧：event 行 + data 行 + 空行。"""
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _make_sse_generator(db: AsyncSession, session: ChatSession, user_content: str,
                        retrieved: list, messages: list, user: User):
    """构造 SSE 生成器（chat / regenerate 共用）。

    流程：落库用户消息 → 流式产出 assistant 回复 → 追加免责声明 → 落库 assistant 消息。
    """
    async def generate():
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

            # 3. 流式结束后追加免责声明（H3），前端可见、随原文一并追溯。
            #    兜底：若 LLM 未按约定自行输出了免责声明（含「不能替代专业」核心句），则不再重复追加。
            full_answer = "".join(collected)
            if "不能替代专业" not in full_answer:
                yield _sse("token", {"content": DISCLAIMER})
                full_answer += DISCLAIMER

            # 4. 落库 assistant 消息，携带来源与免责声明
            sources = [d.get("metadata", {}) for d in retrieved]
            asst_msg = ChatMessage(session_id=session.id, role="assistant",
                                   content=full_answer, sources=sources)
            db.add(asst_msg)
            await db.commit()
            await db.refresh(asst_msg)

            yield _sse("done", {"message_id": asst_msg.id, "sources": sources})
        except Exception:
            # D8：SSE error 事件只下发可行动提示，不泄露内部错误细节（日志保留完整堆栈）
            logger.exception("AI 对话流式生成失败 session_id={}", session.id)
            yield _sse("error", {"message": "AI 服务暂时不可用，请稍后重试"})

    return generate()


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

    return StreamingResponse(
        _make_sse_generator(db, session, user_content, retrieved, messages, user),
        media_type="text/event-stream",
    )


@router.post("/chat/{session_id}/regenerate", summary="重新生成回答（SSE，删除旧问答对后重生成）")
async def regenerate(session_id: int, body: RegenerateIn, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_current_user),
                     _: None = Depends(rate_limiter("chat", settings.RATE_LIMIT_CHAT_MAX))):
    """重新生成：删除指定 assistant 消息及其前一条用户消息（旧问答对），
    再以相同用户问题重新检索、重新生成，避免旧数据残留导致刷新后重复。"""
    result = await db.execute(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == session_id))
    session = result.scalar_one_or_none()
    if session is None or session.user_id != user.id:
        raise BizException(code=5001, message="会话不存在", http_status=404)

    # session.messages 已由 relationship order_by 保证主键（发送顺序）正序
    msgs = list(session.messages)
    target = next((m for m in msgs if m.id == body.message_id), None)
    if target is None or target.role != "assistant":
        raise BizException(code=5002, message="消息不存在", http_status=404)

    # 找到生成该回答的用户问题（其前一条必须是 user 消息）
    idx = msgs.index(target)
    if idx == 0 or msgs[idx - 1].role != "user":
        raise BizException(code=4001, message="该回答没有可重新生成的用户问题", http_status=400)
    user_msg = msgs[idx - 1]
    user_content = user_msg.content

    # 删除旧问答对并重新加载剩余消息（重新生成即替换，不留重复数据）
    await db.delete(user_msg)
    await db.delete(target)
    await db.commit()

    # 显式查询剩余消息作为历史上下文（避免依赖 relationship 刷新在异步下的不确定性）
    result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.id))
    remaining = result.scalars().all()
    history = [{"role": m.role, "content": m.content} for m in remaining]
    retrieved = []
    if settings.RAG_FALLBACK_ENABLED:
        try:
            retrieved = retriever.retrieve(user_content, top_k=settings.RAG_TOP_K)
        except Exception as e:
            logger.warning("RAG 检索失败，降级为基础问答: {}", e)
    messages = build_messages(history, user_content, retrieved)

    return StreamingResponse(
        _make_sse_generator(db, session, user_content, retrieved, messages, user),
        media_type="text/event-stream",
    )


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


@router.delete("/messages/{message_id}", summary="删除消息及其之后所有消息（编辑用户消息用）")
async def delete_message_from(message_id: int, db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_current_user)):
    """删除某条用户消息及其之后的所有消息，供「编辑用户消息」截断后重发。

    校验：消息必须归属当前用户，且为 user 角色（仅用户消息可编辑）。
    删除范围：该会话内 id >= message_id 的所有消息（即该消息及其后续对话）。
    """
    result = await db.execute(
        select(ChatMessage)
        .options(selectinload(ChatMessage.session))
        .where(ChatMessage.id == message_id))
    msg = result.scalar_one_or_none()
    if msg is None or msg.session.user_id != user.id:
        raise BizException(code=5002, message="消息不存在", http_status=404)
    if msg.role != "user":
        raise BizException(code=4001, message="只有用户消息可以编辑", http_status=400)

    # 删除该消息及其后所有消息（id >= message_id，即截断该位置后的对话）
    result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == msg.session_id,
               ChatMessage.id >= message_id))
    targets = result.scalars().all()
    for t in targets:
        await db.delete(t)
    await db.commit()
    return success_response(data={"deleted": len(targets)})


@router.get("/source", summary="获取知识库原文（来源跳转查看）")
async def get_source(path: str = Query(..., description="知识库文件绝对路径"),
                     user: User = Depends(get_current_user)):
    """按 file_path 读取知识库 PDF 原文，供前端「引用来源」点击跳转查看。

    安全：仅允许读取 KB_DIR 目录内的 .pdf 文件（防路径遍历越权访问）。
    """
    kb_dir = os.path.abspath(KB_DIR)
    target = os.path.abspath(path)
    if not target.startswith(kb_dir + os.sep):
        raise BizException(code=4001, message="非法文件路径", http_status=400)
    if not os.path.isfile(target) or not target.lower().endswith(".pdf"):
        raise BizException(code=4001, message="文件不存在", http_status=404)
    try:
        content = extract_document_text(target)
    except Exception:
        logger.exception("读取知识库原文失败 path={}", target)
        raise BizException(code=5001, message="文件读取失败", http_status=500)
    return success_response(data={
        "filename": os.path.basename(target),
        "category": os.path.basename(os.path.dirname(target)),
        "file_path": target,
        "content": content,
        "size": os.path.getsize(target),
    })