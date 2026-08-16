"""角色权限集中定义（G2 权限判断集中化）。

统一维护角色枚举、角色间层级关系与「校验通过/抛错」的助手函数，
供依赖注入（deps.require_role）与业务服务（如隐患派单/验收）复用，
避免各模块散落 `if role not in (...)` 判断导致的权限口径漂移。
"""
from app.core.response import BizException
from app.models.user import User

# 角色常量：与 users.role 列取值一一对应
ROLE_ADMIN = "admin"
ROLE_SAFETY_OFFICER = "safety_officer"
ROLE_EMPLOYEE = "employee"

# 全部合法角色（用于校验入参 / 前端下拉）
ALL_ROLES = (ROLE_ADMIN, ROLE_SAFETY_OFFICER, ROLE_EMPLOYEE)

# 隐患「派单/验收」等管理操作允许的角色
HAZARD_MANAGE_ROLES = (ROLE_ADMIN, ROLE_SAFETY_OFFICER)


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
