"""AI 消息删除端点单元测试（编辑用户消息用）。

delete_message_from 端点（DELETE /ai/messages/{message_id}）：
- 删除该消息及其之后所有消息（id >= message_id），供「编辑用户消息」截断后重发
- 覆盖失败路径（消息不存在 / 越权 / 非 user 消息）与成功路径（删除数量）
依赖 fastapi + jose/passlib，缺依赖时整组 skip。
异步调用用 asyncio.run 包装。
"""
import asyncio
from types import SimpleNamespace

import pytest

for _mod in ("fastapi", "jose", "passlib", "pydantic_settings"):
    pytest.importorskip(_mod)

from app.api.v1 import ai_chat as ai_api
from app.core.response import BizException
from app.models.chat import ChatMessage, ChatSession


def _run(coro):
    return asyncio.run(coro)


def _msg(mid: int, role: str, owner_id: int = 1) -> ChatMessage:
    """构造一条消息，并手动绑定其 session（用于归属校验 msg.session.user_id）。"""
    m = ChatMessage(id=mid, session_id=1, role=role, content="x")
    m.session = ChatSession(id=1, user_id=owner_id, title="t")
    return m


class FakeScalars:
    def __init__(self, items):
        self._items = items or []

    def all(self):
        return self._items


class FakeResult:
    def __init__(self, scalar=None, scalars=None):
        self._scalar = scalar
        self._scalars = scalars

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return FakeScalars(self._scalars)


class FakeDB:
    """按 execute 调用顺序依次返回预设结果（第一次查单条消息，第二次查待删列表）。"""

    def __init__(self, results):
        self._results = results
        self._call_idx = 0
        self.deleted: list = []

    async def execute(self, stmt):
        r = self._results[self._call_idx]
        self._call_idx += 1
        return r

    async def delete(self, obj):
        self.deleted.append(obj)

    async def commit(self):
        pass


def _call_delete(db: FakeDB, message_id: int, user_id: int = 1):
    return _run(ai_api.delete_message_from(
        message_id=message_id,
        db=db,
        user=SimpleNamespace(id=user_id),
    ))


def test_delete_message_not_found():
    # 消息不存在 → 404 / 5002
    db = FakeDB([FakeResult(scalar=None)])
    with pytest.raises(BizException) as exc:
        _call_delete(db, message_id=999)
    assert exc.value.http_status == 404
    assert exc.value.code == 5002


def test_delete_message_ownership_mismatch():
    # 越权访问他人消息 → 404 / 5002（不泄露存在性）
    db = FakeDB([FakeResult(scalar=_msg(3, "user", owner_id=99))])
    with pytest.raises(BizException) as exc:
        _call_delete(db, message_id=3, user_id=1)
    assert exc.value.http_status == 404
    assert exc.value.code == 5002


def test_delete_message_must_be_user_role():
    # 目标消息非 user 角色（assistant 不可编辑）→ 400 / 4001
    db = FakeDB([FakeResult(scalar=_msg(3, "assistant"))])
    with pytest.raises(BizException) as exc:
        _call_delete(db, message_id=3)
    assert exc.value.http_status == 400
    assert exc.value.code == 4001


def test_delete_message_success():
    # 成功路径：删除该消息及之后所有消息（id >= message_id），返回删除数量
    msg = _msg(3, "user")
    targets = [_msg(3, "user"), _msg(4, "assistant"), _msg(5, "user"), _msg(6, "assistant")]
    db = FakeDB([FakeResult(scalar=msg), FakeResult(scalars=targets)])

    resp = _call_delete(db, message_id=3)

    assert resp["data"]["deleted"] == 4
    deleted_ids = {m.id for m in db.deleted}
    assert deleted_ids == {3, 4, 5, 6}
