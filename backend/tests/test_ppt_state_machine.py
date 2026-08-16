"""PPT 状态机单元测试（G3）：生成前状态白名单与资源归属校验。

import ppt 路由模块会实例化 PPTService/PPTGenerator（仅创建输出目录，不加载模型），
测试覆盖失败路径（404/状态白名单拦截）与 failed 重试放行路径，
后台任务通过 monkeypatch 拦截，避免触发真实 LLM 生成。
依赖 fastapi + jose/passlib（路由→deps→security），缺依赖时整组 skip。
异步调用用 asyncio.run 包装，不依赖 pytest-asyncio 插件。
"""
import asyncio
from types import SimpleNamespace

import pytest

for _mod in ("fastapi", "jose", "passlib", "pydantic_settings"):
    pytest.importorskip(_mod)

from app.api.v1 import ppt as ppt_api
from app.core.response import BizException
from app.models.ppt import PptProject


def _run(coro):
    return asyncio.run(coro)


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeDB:
    def __init__(self, project: PptProject | None):
        self._project = project
        self.committed = False

    async def execute(self, stmt):
        # _get_owned_project 只查询 ppt_projects 表
        return FakeResult(self._project)

    async def commit(self):
        self.committed = True


def _project(status: str) -> PptProject:
    return PptProject(id=1, user_id=1, theme="桥梁安全", status=status)


def test_get_owned_project_not_found():
    # 资源不存在 → 404 / 2001
    db = FakeDB(project=None)
    with pytest.raises(BizException) as exc:
        _run(ppt_api._get_owned_project(999, user_id=1, db=db))
    assert exc.value.http_status == 404
    assert exc.value.code == 2001


def test_update_outline_denied_while_generating():
    # 生成中不可再编辑大纲 → 4004（状态校验在访问 request 之前，故 request 可为空）
    db = FakeDB(project=_project("generating"))
    with pytest.raises(BizException) as exc:
        _run(ppt_api.update_outline(
            project_id=1,
            request=None,
            current_user=SimpleNamespace(id=1),
            db=db,
        ))
    assert exc.value.code == 4004


def test_start_generation_requires_outline_confirmed():
    # 未确认大纲（outlining）不允许生成 → 4005
    db = FakeDB(project=_project("outlining"))
    with pytest.raises(BizException) as exc:
        _run(ppt_api.start_generation(
            project_id=1,
            current_user=SimpleNamespace(id=1),
            db=db,
        ))
    assert exc.value.code == 4005


def test_start_generation_allowed_from_failed(monkeypatch):
    # 契约：failed 可重试生成；放行后 status → generating，
    # 后台任务用 monkeypatch 拦截，避免真实调用 LLM
    spawned = []
    monkeypatch.setattr(ppt_api, "_spawn_bg_task", lambda coro: spawned.append(coro))

    project = _project("failed")
    db = FakeDB(project=project)
    resp = _run(ppt_api.start_generation(
        project_id=1,
        current_user=SimpleNamespace(id=1),
        db=db,
    ))
    assert project.status == "generating"
    assert db.committed
    assert resp["data"]["status"] == "generating"
    assert len(spawned) == 1  # 后台任务被安排
