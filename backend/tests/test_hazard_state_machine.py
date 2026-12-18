"""隐患状态机单元测试（G3）：派单 / 整改 / 验收的合法流转与非法流转拦截。

不依赖真实数据库：用 FakeDB 替换 AsyncSession，仅验证业务层状态机与权限逻辑。
依赖 fastapi（BizException 等）与 jose/passlib（deps→security），
本地缺依赖时整组 skip（pytest.importorskip），Docker/CI 环境完整运行。
异步调用统一用 asyncio.run 包装，不依赖 pytest-asyncio 插件。
"""
import asyncio

import pytest

for _mod in ("fastapi", "jose", "passlib", "pydantic_settings"):
    pytest.importorskip(_mod)

from datetime import datetime, timedelta

from app.core.response import BizException
from app.models.hazard import (
    Hazard,
    HazardAssignment,
    HazardRectification,
    HazardReview,
)
from app.models.user import User
from app.schemas.hazard import (
    HazardAssignRequest,
    RectificationSubmitRequest,
    ReviewSubmitRequest,
)
from app.services.hazard_service import HazardService


def _run(coro):
    return asyncio.run(coro)


# ---------- 测试替身 ----------

class FakeResult:
    """模拟 SQLAlchemy Result 的最小实现。"""

    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalar_one(self):
        if self._value is None:
            raise Exception("scalar_one got None")
        return self._value


class FakeDB:
    """按语句 FROM 表名路由返回预设对象的 AsyncSession 替身。"""

    def __init__(self):
        self.committed = False
        self._hazard = None
        self._user = None

    def set_hazard(self, hazard):
        self._hazard = hazard

    def set_user(self, user):
        self._user = user

    async def execute(self, stmt):
        for f in stmt.froms:
            name = getattr(f, "name", None) or getattr(getattr(f, "element", None), "name", None)
            if name == "hazards":
                return FakeResult(self._hazard)
            if name == "users":
                return FakeResult(self._user)
        return FakeResult(None)

    def add(self, obj):
        pass

    async def commit(self):
        self.committed = True

    async def refresh(self, obj):
        # 回填服务端生成的主键/时间戳（等价于数据库 RETURNING）
        if isinstance(obj, HazardRectification):
            obj.id = 1
            obj.submitted_at = datetime.now()
        elif isinstance(obj, HazardReview):
            obj.id = 1
            obj.reviewed_at = datetime.now()


def _make_hazard(status: str, created_at=None) -> Hazard:
    return Hazard(id=1, status=status, created_at=created_at or datetime.now())


def _make_assignee(role: str = "safety_officer") -> User:
    return User(id=101, role=role, real_name="责任人")


# ---------- 派单（pending → processing） ----------

def test_assign_success():
    hazard = _make_hazard("pending")
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(_make_assignee())
    svc = HazardService(db)

    resp = _run(svc.assign(
        hazard_id=1,
        data=HazardAssignRequest(assignee_id=101, deadline=datetime.now() + timedelta(days=3)),
        operator_id=1,
        operator_role="admin",
    ))
    assert hazard.status == "processing"
    assert resp.hazard_id == 1
    assert db.committed


def test_assign_forbidden_for_employee():
    hazard = _make_hazard("pending")
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(_make_assignee())
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.assign(
            hazard_id=1,
            data=HazardAssignRequest(assignee_id=101, deadline=datetime.now() + timedelta(days=3)),
            operator_id=2,
            operator_role="employee",
        ))
    assert exc.value.http_status == 403


def test_assign_wrong_state():
    # 已派单（processing）不可重复派单
    hazard = _make_hazard("processing")
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(_make_assignee())
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.assign(
            hazard_id=1,
            data=HazardAssignRequest(assignee_id=101, deadline=datetime.now() + timedelta(days=3)),
            operator_id=1,
            operator_role="admin",
        ))
    assert exc.value.code == 4001


def test_assign_assignee_must_be_safety_officer():
    hazard = _make_hazard("pending")
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(_make_assignee(role="employee"))  # 责任人不是安全员
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.assign(
            hazard_id=1,
            data=HazardAssignRequest(assignee_id=101, deadline=datetime.now() + timedelta(days=3)),
            operator_id=1,
            operator_role="admin",
        ))
    assert exc.value.code == 1003


def test_assign_deadline_upper_bound():
    # E11：截止时间不得晚于创建时间 30 天
    hazard = _make_hazard("pending", created_at=datetime.now())
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(_make_assignee())
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.assign(
            hazard_id=1,
            data=HazardAssignRequest(
                assignee_id=101, deadline=datetime.now() + timedelta(days=31)
            ),
            operator_id=1,
            operator_role="admin",
        ))
    assert exc.value.code == 1001


# ---------- 整改（processing/rejected → reviewing） ----------

def _hazard_with_assignment(status: str, assignee_id: int = 101) -> Hazard:
    hazard = _make_hazard(status)
    hazard.assignments = [
        HazardAssignment(
            id=1, hazard_id=hazard.id, assigner_id=1, assignee_id=assignee_id,
            deadline=datetime.now() + timedelta(days=7), assigned_at=datetime.now(),
        )
    ]
    return hazard


def test_rectify_success():
    hazard = _hazard_with_assignment("processing", assignee_id=101)
    db = FakeDB()
    db.set_hazard(hazard)
    svc = HazardService(db)

    rect = _run(svc.rectify(
        hazard_id=1,
        data=RectificationSubmitRequest(description="已更换损坏部件并完成现场复查", images=[]),
        operator_id=101,  # 最新 assignment 的责任人
    ))
    assert hazard.status == "reviewing"
    assert rect.id == 1
    assert db.committed


def test_rectify_wrong_state():
    # 未派单（pending）不允许整改
    hazard = _make_hazard("pending")
    db = FakeDB()
    db.set_hazard(hazard)
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.rectify(
            hazard_id=1,
            data=RectificationSubmitRequest(description="按要求完成现场整改并提交反馈", images=[]),
            operator_id=101,
        ))
    assert exc.value.code == 4001


def test_rectify_not_assignee():
    hazard = _hazard_with_assignment("processing", assignee_id=101)
    db = FakeDB()
    db.set_hazard(hazard)
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.rectify(
            hazard_id=1,
            data=RectificationSubmitRequest(description="按要求完成现场整改并提交反馈", images=[]),
            operator_id=999,  # 不是责任人
        ))
    assert exc.value.code == 4003
    assert exc.value.http_status == 403


# ---------- 验收（reviewing → closed/rejected） ----------

def test_review_approve_closes():
    hazard = _make_hazard("reviewing")
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(User(id=1, role="admin", real_name="审核员"))
    svc = HazardService(db)

    resp = _run(svc.review(
        hazard_id=1,
        data=ReviewSubmitRequest(result="approved", comment="整改到位"),
        operator_id=1,
        operator_role="admin",
    ))
    assert hazard.status == "closed"
    assert resp.result == "approved"


def test_review_reject_back_to_rectifying():
    # 验收驳回 → 状态回到整改（rejected），可继续整改
    hazard = _make_hazard("reviewing")
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(User(id=1, role="admin", real_name="审核员"))
    svc = HazardService(db)

    resp = _run(svc.review(
        hazard_id=1,
        data=ReviewSubmitRequest(result="rejected", comment="整改不彻底"),
        operator_id=1,
        operator_role="admin",
    ))
    assert hazard.status == "rejected"
    assert resp.result == "rejected"


def test_review_forbidden_for_employee():
    hazard = _make_hazard("reviewing")
    db = FakeDB()
    db.set_hazard(hazard)
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.review(
            hazard_id=1,
            data=ReviewSubmitRequest(result="approved", comment="ok"),
            operator_id=2,
            operator_role="employee",
        ))
    assert exc.value.code == 1003


def test_review_wrong_state():
    # 非 reviewing 状态不允许验收
    hazard = _make_hazard("processing")
    db = FakeDB()
    db.set_hazard(hazard)
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.review(
            hazard_id=1,
            data=ReviewSubmitRequest(result="approved", comment="ok"),
            operator_id=1,
            operator_role="admin",
        ))
    assert exc.value.code == 4001


def test_review_reject_requires_comment_service_guard():
    # E12 服务层兜底：绕过 schema 的调用方（comment 为空白）也必须被拦截
    hazard = _make_hazard("reviewing")
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(User(id=1, role="admin", real_name="审核员"))
    svc = HazardService(db)

    class _RawData:
        result = "rejected"
        comment = "   "

    with pytest.raises(BizException) as exc:
        _run(svc.review(
            hazard_id=1,
            data=_RawData(),
            operator_id=1,
            operator_role="admin",
        ))
    assert exc.value.code == 1001


def test_review_assignee_cannot_review_own():
    # 职责分离（SoD）：该单当前责任人不允许验收自己整改的隐患（自审拦截）
    hazard = _hazard_with_assignment("reviewing", assignee_id=101)
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(User(id=101, role="safety_officer", real_name="责任人"))
    svc = HazardService(db)

    with pytest.raises(BizException) as exc:
        _run(svc.review(
            hazard_id=1,
            data=ReviewSubmitRequest(result="approved", comment="整改到位"),
            operator_id=101,  # 正是该单最新 assignment 的责任人
            operator_role="safety_officer",
        ))
    assert exc.value.code == 1003
    assert exc.value.http_status == 403


def test_review_non_assignee_safety_officer_allowed():
    # 非责任人的安全员可正常验收（防止职责分离约束过度）
    hazard = _hazard_with_assignment("reviewing", assignee_id=101)
    db = FakeDB()
    db.set_hazard(hazard)
    db.set_user(User(id=202, role="safety_officer", real_name="审核员"))
    svc = HazardService(db)

    resp = _run(svc.review(
        hazard_id=1,
        data=ReviewSubmitRequest(result="approved", comment="整改到位"),
        operator_id=202,  # 非该单责任人
        operator_role="safety_officer",
    ))
    assert hazard.status == "closed"
    assert resp.result == "approved"
