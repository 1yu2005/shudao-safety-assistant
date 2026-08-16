"""角色权限校验单元测试（G3）：require_role 工厂。

直接调用 require_role("admin") 返回的校验函数并注入 current_user，
绕过 Depends（显式传参覆盖默认值），验证角色匹配/不匹配的返回与抛错。
依赖 fastapi + jose/passlib（deps→security），缺依赖时整组 skip。
异步调用用 asyncio.run 包装，不依赖 pytest-asyncio 插件。
"""
import asyncio

import pytest

for _mod in ("fastapi", "jose", "passlib", "pydantic_settings"):
    pytest.importorskip(_mod)

from app.core.deps import require_role
from app.core.response import BizException
from app.models.user import User


def _user(role: str) -> User:
    return User(id=1, username="tester", role=role)


def test_admin_allowed():
    check = require_role("admin")
    user = _user("admin")
    assert asyncio.run(check(current_user=user)) is user


def test_admin_role_denied_for_employee():
    check = require_role("admin")
    with pytest.raises(BizException) as exc:
        asyncio.run(check(current_user=_user("employee")))
    assert exc.value.http_status == 403
    assert exc.value.code == 1003


def test_admin_role_denied_for_safety_officer():
    # 角色为严格相等匹配：安全员不视为管理员
    check = require_role("admin")
    with pytest.raises(BizException) as exc:
        asyncio.run(check(current_user=_user("safety_officer")))
    assert exc.value.http_status == 403


def test_safety_officer_role():
    check = require_role("safety_officer")
    user = _user("safety_officer")
    assert asyncio.run(check(current_user=user)) is user
