"""AI 对话重新生成端点单元测试：旧问答对删除与归属/前置校验。

regenerate 端点（POST /ai/chat/{session_id}/regenerate）：
- 删除指定 assistant 消息及其前一条 user 消息（旧问答对）后重新生成
- 覆盖失败路径（会话不存在 / 消息不存在 / 无前置用户问题）与成功路径（删除旧问答对、返回 SSE）
- 后台 LLM 生成通过 monkeypatch 关闭 RAG 拦截（不迭代响应体，不触发 stream_chat）
依赖 fastapi + jose/passlib，缺依赖时整组 skip。
异步调用用 asyncio.run 包装，不依赖 pytest-asyncio 插件。
"""
import asyncio
from types import SimpleNamespace

import pytest

for _mod in ("fastapi", "jose", "passlib", "pydantic_settings"):
    pytest.importorskip(_mod)

from fastapi.responses import StreamingResponse

from app.api.v1 import ai_chat as ai_api
from app.core.response import BizException
from app.models.chat import ChatMessage, ChatSession
from app.schemas.chat import RegenerateIn


def _run(coro):
    return asyncio.run(coro)


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeScalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class FakeMessageResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return FakeScalars(self._rows)


def _msg(mid: int, role: str, content: str = "x") -> ChatMessage:
    return ChatMessage(id=mid, session_id=1, role=role, content=content)


class FakeDB:
    def __init__(self, session: ChatSession | None):
        self._session = session
        self.deleted: list = []
        self._execute_count = 0

    async def execute(self, stmt):
        # 第一次查询：返回会话（scalar_one_or_none）；第二次：返回删除后的剩余消息（scalars().all()）
        self._execute_count += 1
        if self._execute_count == 1:
            return FakeResult(self._session)
        deleted_ids = {m.id for m in self.deleted}
        remaining = [m for m in (self._session.messages if self._session else [])
                     if m.id not in deleted_ids]
        return FakeMessageResult(remaining)

    async def delete(self, obj):
        self.deleted.append(obj)

    async def commit(self):
        pass


def _call_regenerate(db: FakeDB, message_id: int, monkeypatch, user_id: int = 1):
    # 关闭 RAG（避免测试环境加载 embedding/连接 Milvus），并拦截 retriever
    monkeypatch.setattr(ai_api.settings, "RAG_FALLBACK_ENABLED", False)
    monkeypatch.setattr(
        ai_api, "retriever",
        SimpleNamespace(retrieve=lambda *a, **k: []),
    )
    return _run(ai_api.regenerate(
        session_id=1,
        body=RegenerateIn(message_id=message_id),
        db=db,
        user=SimpleNamespace(id=user_id),
        _=None,
    ))


def test_regenerate_session_not_found(monkeypatch):
    # 会话不存在 → 404 / 5001
    db = FakeDB(session=None)
    with pytest.raises(BizException) as exc:
        _call_regenerate(db, message_id=1, monkeypatch=monkeypatch)
    assert exc.value.http_status == 404
    assert exc.value.code == 5001


def test_regenerate_session_ownership_mismatch(monkeypatch):
    # 越权访问他人会话 → 404 / 5001（不泄露会话存在性）
    session = ChatSession(id=1, user_id=99, title="别人的会话", messages=[])
    db = FakeDB(session=session)
    with pytest.raises(BizException) as exc:
        _call_regenerate(db, message_id=1, monkeypatch=monkeypatch, user_id=1)
    assert exc.value.http_status == 404
    assert exc.value.code == 5001


def test_regenerate_message_not_found(monkeypatch):
    # message_id 不在该会话 → 404 / 5002
    session = ChatSession(
        id=1, user_id=1, title="测试",
        messages=[_msg(1, "user"), _msg(2, "assistant")],
    )
    db = FakeDB(session=session)
    with pytest.raises(BizException) as exc:
        _call_regenerate(db, message_id=999, monkeypatch=monkeypatch)
    assert exc.value.http_status == 404
    assert exc.value.code == 5002


def test_regenerate_target_must_be_assistant(monkeypatch):
    # 目标消息不是 assistant（用户消息不可重生成）→ 404 / 5002
    session = ChatSession(
        id=1, user_id=1, title="测试",
        messages=[_msg(1, "user"), _msg(2, "assistant")],
    )
    db = FakeDB(session=session)
    with pytest.raises(BizException) as exc:
        _call_regenerate(db, message_id=1, monkeypatch=monkeypatch)
    assert exc.value.http_status == 404
    assert exc.value.code == 5002


def test_regenerate_no_preceding_user(monkeypatch):
    # assistant 是第一条消息（无前置用户问题）→ 400 / 4001
    session = ChatSession(
        id=1, user_id=1, title="测试",
        messages=[_msg(1, "assistant")],
    )
    db = FakeDB(session=session)
    with pytest.raises(BizException) as exc:
        _call_regenerate(db, message_id=1, monkeypatch=monkeypatch)
    assert exc.value.http_status == 400
    assert exc.value.code == 4001


def test_regenerate_deletes_old_pair(monkeypatch):
    # 成功路径：删除目标 assistant 及其前一条 user 消息，返回 SSE 流
    session = ChatSession(
        id=1, user_id=1, title="测试",
        messages=[_msg(1, "user"), _msg(2, "assistant"),
                  _msg(3, "user", content="重新生成的问题"), _msg(4, "assistant")],
    )
    db = FakeDB(session=session)
    resp = _call_regenerate(db, message_id=4, monkeypatch=monkeypatch)

    # 仅删除旧问答对（id=3 user + id=4 assistant），保留更早的历史（id=1/2）
    deleted_ids = {m.id for m in db.deleted}
    assert deleted_ids == {3, 4}
    assert resp is not None
    assert isinstance(resp, StreamingResponse)
