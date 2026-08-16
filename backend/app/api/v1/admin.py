"""
管理员 API — 用户管理 / 角色赋予 / 注册审批 / 审计日志查询 / 控制台看板。

前缀 /api/v1/admin（main.py 中 include_router(admin.router, prefix="/api/v1/admin")）。
全部端点 require_role("admin") 保护，非 admin 一律 403。

任务映射：
- C1 管理员用户管理：GET/PUT /users、PUT /users/{id}/disable|enable
- C2 管理员赋予角色：PUT /users/{id}/role
- D9 注册审批：POST /users/{id}/approve|reject
- D4 审计日志：GET /audit-logs（敏感操作写入点见各端点）
- E3 管理员控制台：GET /dashboard/stats（用户/隐患/会话/PPT 汇总）
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import require_role
from app.core.permissions import require_permission
from app.core.response import BizException, success_response
from app.models.audit_log import AuditLog
from app.models.chat import ChatMessage, ChatSession
from app.models.hazard import Hazard
from app.models.llm_call_log import LlmCallLog
from app.models.ppt import PptProject
from app.models.user import User
from app.schemas.auth import (
    AdminChangeRoleRequest,
    AdminUserUpdateRequest,
    DisableUserRequest,
    RejectUserRequest,
)
from app.services.audit_service import record_audit
from app.services.notification_service import notify_user

router = APIRouter()


def _client_info(request: Request) -> tuple[str | None, str | None]:
    """从请求中提取 IP 与 User-Agent，供审计日志记录。"""
    ip = request.client.host if request.client else None
    ua = request.headers.get("User-Agent", "")
    return ip, ua


def _verify_sensitive_action(admin: User, verification_password: str) -> None:
    """D3 敏感操作二次校验：核对操作人登录密码。

    密码错误一律 401（与登录失败同码，不暴露细节）；未携带密码由
    schema 必填约束拦截，不会走到这里。
    """
    from app.core.security import verify_password

    if not verify_password(verification_password, admin.password_hash):
        raise BizException(code=1002, message="操作人密码校验失败", http_status=401)


@router.get("/users", summary="管理员：用户列表（分页+筛选）")
async def admin_list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    role: str | None = Query(None, description="按角色筛选"),
    is_active: bool | None = Query(None, description="按启用状态筛选"),
    search: str | None = Query(None, description="用户名/真实姓名模糊搜索"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """管理员用户列表：返回完整字段（含联系方式/最后登录/审批状态）。"""
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(or_(User.username.like(like), User.real_name.like(like)))

    # 总数
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    # 分页数据（按 id 倒序，新用户在前便于审批）
    result = await db.execute(
        stmt.order_by(User.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    users = result.scalars().all()

    return success_response(data={
        "items": [
            {
                "id": u.id,
                "username": u.username,
                "real_name": u.real_name,
                "role": u.role,
                "department": u.department,
                "phone": u.phone,
                "email": u.email,
                "avatar_url": u.avatar_url,
                "is_active": u.is_active,
                "approval_status": u.approval_status,
                "created_at": u.created_at.isoformat() if u.created_at else None,
                "last_login": u.last_login.isoformat() if u.last_login else None,
            }
            for u in users
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    })


@router.put("/users/{user_id}", summary="管理员：编辑用户非敏感信息")
async def admin_update_user(
    user_id: int,
    req: AdminUserUpdateRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """编辑用户实名/部门/电话/邮箱/头像；username/role/is_active 不可经此修改。"""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise BizException(code=2001, message="用户不存在", http_status=404)

    payload = req.model_dump(exclude_unset=True)
    for field, value in payload.items():
        if value is not None:
            setattr(user, field, value)
    await db.commit()
    return success_response(message="用户信息已更新")


@router.put("/users/{user_id}/disable", summary="管理员：禁用账号（D3 二次校验）")
async def admin_disable_user(
    user_id: int,
    req: DisableUserRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    """禁用账号（D3 敏感操作：需操作人密码二次校验）；禁止禁用自己。"""
    _verify_sensitive_action(admin, req.verification_password)

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise BizException(code=2001, message="用户不存在", http_status=404)
    if user.id == admin.id:
        raise BizException(code=1001, message="不能禁用当前登录账号")
    if not user.is_active:
        return success_response(message="账号已是禁用状态")

    user.is_active = False
    ip, ua = _client_info(request)
    await record_audit(
        db, user_id=admin.id, action_type="user_disable",
        target_type="user", target_id=user.id,
        details={"username": user.username, "verified": True},
        ip_address=ip, user_agent=ua,
    )
    await db.commit()
    return success_response(message="账号已禁用")


@router.put("/users/{user_id}/enable", summary="管理员：启用账号")
async def admin_enable_user(
    user_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    """启用账号。"""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise BizException(code=2001, message="用户不存在", http_status=404)
    if user.is_active:
        return success_response(message="账号已是启用状态")

    user.is_active = True
    ip, ua = _client_info(request)
    await record_audit(
        db, user_id=admin.id, action_type="user_enable",
        target_type="user", target_id=user.id, details={"username": user.username},
        ip_address=ip, user_agent=ua,
    )
    await db.commit()
    return success_response(message="账号已启用")


@router.put("/users/{user_id}/role", summary="管理员：赋予/降级用户角色（D3 二次校验）")
async def admin_change_role(
    user_id: int,
    req: AdminChangeRoleRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    """角色变更（C2，D3 敏感操作：需操作人密码二次校验）；不能修改自己的角色。"""
    _verify_sensitive_action(admin, req.verification_password)

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise BizException(code=2001, message="用户不存在", http_status=404)

    # 防呆：不能修改自己的角色，避免误把自己降级导致系统失去管理员
    if user.id == admin.id:
        raise BizException(code=1001, message="不能修改自己的角色")

    old_role = user.role
    if old_role == req.role:
        raise BizException(code=1001, message="角色未发生变化")

    user.role = req.role
    ip, ua = _client_info(request)
    await record_audit(
        db, user_id=admin.id, action_type="user_role_change",
        target_type="user", target_id=user.id,
        details={"username": user.username, "old_role": old_role, "new_role": req.role, "verified": True},
        ip_address=ip, user_agent=ua,
    )
    await db.commit()
    return success_response(data={
        "id": user.id,
        "username": user.username,
        "role": user.role,
    }, message="角色已更新")


@router.post("/users/{user_id}/approve", summary="管理员：通过注册申请")
async def admin_approve_user(
    user_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    """审批通过（D9）：approval_status pending → approved。"""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise BizException(code=2001, message="用户不存在", http_status=404)
    if user.approval_status == "approved":
        return success_response(message="该用户已审批通过")

    user.approval_status = "approved"
    ip, ua = _client_info(request)
    await record_audit(
        db, user_id=admin.id, action_type="user_approve",
        target_type="user", target_id=user.id, details={"username": user.username},
        ip_address=ip, user_agent=ua,
    )
    # E1：审批通过通知申请人
    await notify_user(
        db,
        user_id=user.id,
        type="register_approve",
        title="账号审批通过",
        content="您的账号已通过管理员审批，现在可以正常登录使用系统。",
        related_type="user",
        related_id=user.id,
    )
    await db.commit()
    return success_response(message="审批通过")


@router.post("/users/{user_id}/reject", summary="管理员：拒绝注册申请")
async def admin_reject_user(
    user_id: int,
    req: RejectUserRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    """审批拒绝（D9）：approval_status → rejected，拒绝原因写入审计。"""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise BizException(code=2001, message="用户不存在", http_status=404)
    if user.approval_status == "rejected":
        return success_response(message="该用户已被拒绝")

    user.approval_status = "rejected"
    ip, ua = _client_info(request)
    await record_audit(
        db, user_id=admin.id, action_type="user_reject",
        target_type="user", target_id=user.id,
        details={"username": user.username, "reason": req.reason},
        ip_address=ip, user_agent=ua,
    )
    # E1：审批拒绝通知申请人（附拒绝原因）
    await notify_user(
        db,
        user_id=user.id,
        type="register_approve",
        title="账号审批被拒绝",
        content=f"您的账号注册申请被拒绝，原因：{req.reason or '未填写'}",
        related_type="user",
        related_id=user.id,
    )
    await db.commit()
    return success_response(message="已拒绝该用户")


@router.get("/audit-logs", summary="管理员：查询审计日志（分页+筛选）")
async def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    action_type: str | None = Query(None, description="操作类型筛选"),
    target_type: str | None = Query(None, description="目标类型筛选"),
    user_id: int | None = Query(None, description="操作人 ID 筛选"),
    start_date: datetime | None = Query(None, description="起始时间（含）"),
    end_date: datetime | None = Query(None, description="结束时间（含）"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """审计日志查询：按操作类型/目标/操作人/时间范围筛选，时间倒序。"""
    stmt = select(AuditLog).options(selectinload(AuditLog.operator))
    if action_type:
        stmt = stmt.where(AuditLog.action_type == action_type)
    if target_type:
        stmt = stmt.where(AuditLog.target_type == target_type)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if start_date:
        stmt = stmt.where(AuditLog.created_at >= start_date)
    if end_date:
        stmt = stmt.where(AuditLog.created_at <= end_date)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    result = await db.execute(
        stmt.order_by(AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    logs = result.scalars().all()

    return success_response(data={
        "items": [
            {
                "id": l.id,
                "user_id": l.user_id,
                "operator_name": l.operator.real_name if l.operator else None,
                "action_type": l.action_type,
                "target_type": l.target_type,
                "target_id": l.target_id,
                "details": l.details,
                "ip_address": l.ip_address,
                "user_agent": l.user_agent,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    })


@router.get("/dashboard/stats", summary="管理员：控制台汇总看板（E3）")
async def dashboard_stats(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """管理员控制台聚合数据：用户/隐患/会话/PPT 汇总 + 近 7 日隐患趋势。"""
    # ---- 用户 ----
    total_users = (await db.execute(select(func.count(User.id)))).scalar() or 0
    by_role = {role: 0 for role in ("admin", "safety_officer", "employee")}
    role_rows = (await db.execute(
        select(User.role, func.count(User.id)).group_by(User.role)
    )).all()
    by_role.update({row[0]: row[1] for row in role_rows})
    pending_approval = (await db.execute(
        select(func.count(User.id)).where(User.approval_status == "pending")
    )).scalar() or 0

    # ---- 隐患 ----
    total_hazards = (await db.execute(select(func.count(Hazard.id)))).scalar() or 0
    closed_hazards = (await db.execute(
        select(func.count(Hazard.id)).where(Hazard.status == "closed")
    )).scalar() or 0
    rectification_rate = round(closed_hazards / total_hazards, 2) if total_hazards > 0 else 0.0
    by_status = {s: 0 for s in ("pending", "processing", "reviewing", "closed", "rejected")}
    status_rows = (await db.execute(
        select(Hazard.status, func.count(Hazard.id)).group_by(Hazard.status)
    )).all()
    by_status.update({row[0]: row[1] for row in status_rows})

    # 近 7 日隐患上报趋势（YYYY-MM-DD → 数量，缺失日期记 0）
    trend_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6)
    trend_rows = (await db.execute(
        select(func.date_format(Hazard.created_at, "%Y-%m-%d"), func.count(Hazard.id))
        .where(Hazard.created_at >= trend_start)
        .group_by(func.date_format(Hazard.created_at, "%Y-%m-%d"))
    )).all()
    trend_map = {str(row[0]): row[1] for row in trend_rows}
    hazard_trend = [
        {"date": (trend_start + timedelta(days=i)).strftime("%Y-%m-%d"),
         "count": trend_map.get((trend_start + timedelta(days=i)).strftime("%Y-%m-%d"), 0)}
        for i in range(7)
    ]

    # ---- AI 会话 ----
    total_sessions = (await db.execute(select(func.count(ChatSession.id)))).scalar() or 0
    total_messages = (await db.execute(select(func.count(ChatMessage.id)))).scalar() or 0

    # ---- PPT ----
    total_ppt = (await db.execute(select(func.count(PptProject.id)))).scalar() or 0
    completed_ppt = (await db.execute(
        select(func.count(PptProject.id)).where(PptProject.status == "completed")
    )).scalar() or 0

    return success_response(data={
        "users": {"total": total_users, "by_role": by_role, "pending_approval": pending_approval},
        "hazards": {
            "total": total_hazards,
            "closed": closed_hazards,
            "rectification_rate": rectification_rate,
            "by_status": by_status,
            "trend_7d": hazard_trend,
        },
        "chat": {"sessions": total_sessions, "messages": total_messages},
        "ppt": {"total": total_ppt, "completed": completed_ppt},
    })


@router.get("/llm/costs", summary="管理员：LLM 成本与调用量统计（F10）")
async def llm_cost_stats(
    days: int = Query(7, ge=1, le=90, description="统计窗口（天）"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("llm:cost_view")),
):
    """LLM 调用成本看板：窗口内总成本/调用次数 + 按场景/模型拆分 + Top 用户。

    token 数优先取真实 usage，缺失时按字符估算并标记（估算成本仅供参考）。
    """
    start = datetime.now() - timedelta(days=days)

    # 1. 总体汇总（单次聚合，避免多次全表扫描）
    total_row = (await db.execute(
        select(
            func.count(LlmCallLog.id),
            func.coalesce(func.sum(LlmCallLog.cost), 0.0),
            func.coalesce(func.sum(LlmCallLog.prompt_tokens), 0),
            func.coalesce(func.sum(LlmCallLog.completion_tokens), 0),
            func.coalesce(func.sum(LlmCallLog.duration_ms), 0),
        ).where(LlmCallLog.created_at >= start)
    )).one()
    total_calls, total_cost, total_prompt_tokens, total_completion_tokens, total_duration_ms = total_row

    # 2. 按场景拆分
    by_scene_rows = (await db.execute(
        select(LlmCallLog.scene, func.count(LlmCallLog.id), func.coalesce(func.sum(LlmCallLog.cost), 0.0))
        .where(LlmCallLog.created_at >= start)
        .group_by(LlmCallLog.scene)
    )).all()
    by_scene = [{"scene": r[0], "calls": r[1], "cost": round(r[2], 6)} for r in by_scene_rows]

    # 3. 按模型拆分
    by_model_rows = (await db.execute(
        select(LlmCallLog.model, func.count(LlmCallLog.id), func.coalesce(func.sum(LlmCallLog.cost), 0.0))
        .where(LlmCallLog.created_at >= start)
        .group_by(LlmCallLog.model)
    )).all()
    by_model = [{"model": r[0], "calls": r[1], "cost": round(r[2], 6)} for r in by_model_rows]

    # 4. Top 用户（按成本降序，取前 10）
    top_user_rows = (await db.execute(
        select(
            LlmCallLog.user_id,
            func.count(LlmCallLog.id),
            func.coalesce(func.sum(LlmCallLog.cost), 0.0),
        )
        .where(LlmCallLog.created_at >= start, LlmCallLog.user_id.is_not(None))
        .group_by(LlmCallLog.user_id)
        .order_by(func.sum(LlmCallLog.cost).desc())
        .limit(10)
    )).all()
    top_users = [{"user_id": r[0], "calls": r[1], "cost": round(r[2], 6)} for r in top_user_rows]

    return success_response(data={
        "window_days": days,
        "total": {
            "calls": total_calls,
            "cost": round(total_cost, 6),
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
            "duration_ms": total_duration_ms,
        },
        "by_scene": by_scene,
        "by_model": by_model,
        "top_users": top_users,
    })


@router.get("/ai/feedback-stats", summary="管理员：AI 问答反馈统计（赞/踩条数）")
async def ai_feedback_stats(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """AI 回答点赞/点踩统计：赞/踩条数、点赞率 + 最近被点踩的消息列表。

    口径说明：chat_messages.feedback 为单值字段（1=赞/0=踩/null=未评），
    消息归属单一用户、仅评价一次，故按「条数」统计，非投票式计数。
    """
    liked = (await db.execute(
        select(func.count(ChatMessage.id)).where(ChatMessage.feedback == 1)
    )).scalar() or 0
    disliked = (await db.execute(
        select(func.count(ChatMessage.id)).where(ChatMessage.feedback == 0)
    )).scalar() or 0
    total_feedback = liked + disliked
    liked_rate = round(liked / total_feedback, 4) if total_feedback > 0 else 0.0

    # 最近被点踩的消息（feedback=0，按 id 倒序取前 20 条，content 截断避免响应过长）
    recent_rows = (await db.execute(
        select(ChatMessage)
        .where(ChatMessage.feedback == 0)
        .order_by(ChatMessage.id.desc())
        .limit(20)
    )).scalars().all()

    return success_response(data={
        "total_feedback": total_feedback,
        "liked": liked,
        "disliked": disliked,
        "liked_rate": liked_rate,
        "recent_disliked": [
            {
                "id": m.id,
                "session_id": m.session_id,
                "content": (m.content or "")[:200],
                "feedback": m.feedback,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in recent_rows
        ],
    })
