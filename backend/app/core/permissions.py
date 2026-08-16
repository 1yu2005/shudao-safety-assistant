"""角色权限集中定义（G2 权限判断集中化 + C3 角色权限矩阵）。

统一维护角色枚举、角色-权限映射（ROLE_PERMISSIONS）与「校验通过/抛错」的
助手函数，供依赖注入（deps.require_role / require_roles / require_permission）
与业务服务（如隐患派单/验收）复用，避免各模块散落 `if role not in (...)`。

权限变更只改本文件，不散落各处业务代码。
"""
from typing import Callable

from app.core.response import BizException
from app.models.user import User

# 角色常量：与 users.role 列取值一一对应
ROLE_ADMIN = "admin"
ROLE_SAFETY_OFFICER = "safety_officer"
ROLE_EMPLOYEE = "employee"

# 全部合法角色（用于校验入参 / 前端下拉）
ALL_ROLES = (ROLE_ADMIN, ROLE_SAFETY_OFFICER, ROLE_EMPLOYEE)

# 隐患「派单/验收」等管理操作允许的角色（G2 遗留角色组，C3 后由 ROLE_PERMISSIONS 派生）
HAZARD_MANAGE_ROLES = (ROLE_ADMIN, ROLE_SAFETY_OFFICER)

# ---------- C3 角色-权限矩阵（action → 允许角色） ----------
# 说明：action 命名 <资源>:<操作>，与既有代码的实际判断一一对应，
# 禁止凭空臆造权限点。新增权限先加 action，再在各业务点引用。
ROLE_PERMISSIONS: dict[str, set[str]] = {
    ROLE_ADMIN: {
        "user:manage",        # 用户管理（列表/编辑/禁用/启用）
        "user:change_role",   # 角色赋予/降级（C2）
        "user:approve",       # 注册审批（D9）
        "audit:view",         # 审计日志查询（D4）
        "stats:view",         # 统计/控制台看板（E3）
        "kb:manage",          # 知识库管理（E4/H2）
        "ppt:template_manage",  # PPT 模板管理（E5）
        "llm:cost_view",      # LLM 成本统计（F10）
        "hazard:report", "hazard:assign", "hazard:rectify", "hazard:review",
        "ppt:create", "ai:chat",
    },
    ROLE_SAFETY_OFFICER: {
        "hazard:report", "hazard:assign", "hazard:rectify", "hazard:review",
        "stats:view", "ai:chat", "ppt:create",
    },
    ROLE_EMPLOYEE: {
        "hazard:report", "hazard:rectify", "ai:chat", "ppt:create",
    },
}


def check_permission(role: str, action: str) -> bool:
    """判断某角色是否拥有某 action 权限（权限矩阵唯一查询口）。"""
    return action in ROLE_PERMISSIONS.get(role, set())


def has_role(user_role: str, allowed_roles) -> bool:
    """判断角色是否在允许列表内（allowed_roles 元素为 ROLE_* 常量）。"""
    return user_role in allowed_roles


def ensure_roles(user: User | str, allowed_roles, message: str | None = None) -> None:
    """角色校验：不满足时抛 403 BizException（权限口径唯一出口）。

    user 可为 User 对象（取 .role）或角色字符串（服务层只持有 role 时使用）。
    """
    role = user.role if isinstance(user, User) else user
    if not has_role(role, allowed_roles):
        raise BizException(
            code=1003,
            message=message or f"需要 {allowed_roles} 角色权限",
            http_status=403,
        )


def ensure_permission(user: User, action: str, message: str | None = None) -> None:
    """权限校验：用户缺少 action 权限时抛 403（服务层调用点统一出口）。"""
    if not check_permission(user.role, action):
        raise BizException(
            code=1003,
            message=message or f"权限不足：需要 {action} 权限",
            http_status=403,
        )


def require_permission(action: str) -> Callable:
    """FastAPI 依赖工厂：校验当前用户拥有指定 action（细粒度权限）。

    用法：Depends(require_permission("hazard:assign"))，返回当前用户对象。
    """
    from fastapi import Depends

    from app.core.deps import get_current_user

    async def _check(current_user: User = Depends(get_current_user)) -> User:
        ensure_permission(current_user, action)
        return current_user

    return _check
