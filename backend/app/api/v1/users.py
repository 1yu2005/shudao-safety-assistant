"""
用户列表 API — 为隐患派单弹窗提供责任人（安全员）下拉数据。

端点：GET /api/v1/users?role=safety_officer（需登录）
权限：所有已登录用户可调用（前端已按角色控制按钮显隐）。
安全：仅返回 {id, username, real_name, role, department} 精简字段，
     不暴露手机号 / 邮箱 / 头像等敏感信息。
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.response import success_response
from app.models.user import User

router = APIRouter()


@router.get("", summary="用户列表（派单责任人选择用）")
async def list_users(
    role: str | None = Query(None, description="按角色过滤，如 safety_officer"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """按可选 role 过滤返回用户列表，用于派单时选择责任人。"""
    stmt = select(User).order_by(User.id)
    if role:
        stmt = stmt.where(User.role == role)

    result = await db.execute(stmt)
    users = result.scalars().all()

    return success_response(data={
        "items": [
            {
                "id": u.id,
                "username": u.username,
                "real_name": u.real_name,
                "role": u.role,
                "department": u.department,
            }
            for u in users
        ]
    })
