"""
隐患 Service 层 — 包含状态机、权限控制、分页查询、统计分析。

实现隐患全生命周期管理：
- 上报 → 派单 → 整改 → 验收 → 闭环/驳回回流
- RBAC 权限控制：admin 全部，safety_officer 派单/验收，employee 只看自己上报的
- 状态机校验：非法状态转换抛 4001，非责任人操作抛 4003
- 分页查询、时间线构建、统计分析
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from dateutil.relativedelta import relativedelta
from fastapi import Depends
from sqlalchemy import and_, asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.exc import StaleDataError

from app.core.database import get_db
from app.core.permissions import check_permission
from app.core.response import BizException
from app.models.hazard import Hazard, HazardAssignment, HazardRectification, HazardReview
from app.models.user import User
from app.schemas.hazard import (
    HazardAssignRequest,
    HazardAssignResponse,
    HazardCreate,
    HazardDetailResponse,
    HazardLevel,
    HazardListItem,
    HazardListQuery,
    HazardResponse,
    HazardStatus,
    MonthlyTrendItem,
    RectificationResponse,
    RectificationSubmitRequest,
    ReviewResponse,
    ReviewSubmitRequest,
    StatsResponse,
    TimelineItem,
)
from app.services.notification_service import notify_user


class HazardService:
    """隐患管理服务类 — 封装隐患全生命周期业务逻辑。"""

    def __init__(self, db: AsyncSession):
        self.db = db

    # G8：乐观锁提交。version 冲突时 SQLAlchemy 抛 StaleDataError，
    # 回滚并转 409 提示用户刷新重试，避免并发覆盖。
    async def _commit_with_lock(self) -> None:
        try:
            await self.db.commit()
        except StaleDataError:
            await self.db.rollback()
            raise BizException(
                code=1001,
                message="数据已被他人修改，请刷新后重试",
                http_status=409,
            )

    # ---- CRUD 核心方法 ----

    async def create(self, data: HazardCreate, reporter_id: int) -> Hazard:
        """上报隐患：创建隐患记录，状态设为 pending。"""
        hazard = Hazard(
            reporter_id=reporter_id,
            title=data.title,
            description=data.description,
            level=data.level.value,
            category=data.category.value,
            status="pending",
            location=data.location,
            images=data.images or [],
        )
        self.db.add(hazard)
        await self.db.commit()
        await self.db.refresh(hazard)
        return hazard

    async def list_paginated(
        self, 
        query: HazardListQuery, 
        user_id: Optional[int] = None, 
        user_role: Optional[str] = None
    ) -> tuple[list[HazardListItem], int]:
        """隐患列表分页查询，支持筛选/排序/权限控制。"""
        # 1. 构建查询条件
        conditions = []
        if query.status:
            conditions.append(Hazard.status == query.status.value)
        if query.level:
            conditions.append(Hazard.level == query.level.value)
        if query.category:
            conditions.append(Hazard.category == query.category.value)
        if query.keyword:
            kw = f"%{query.keyword}%"
            conditions.append(or_(
                Hazard.title.ilike(kw),
                Hazard.description.ilike(kw),
            ))
        if query.start_date:
            conditions.append(Hazard.created_at >= query.start_date)
        if query.end_date:
            conditions.append(Hazard.created_at <= query.end_date)

        # 2. 权限控制：普通员工只能看自己上报的
        if user_role == "employee":
            conditions.append(Hazard.reporter_id == user_id)

        where_clause = and_(*conditions) if conditions else True

        # 3. 分页查询（列表项）
        order_col = getattr(Hazard, query.sort_by, Hazard.created_at)
        order = desc(order_col) if query.sort_order == "desc" else asc(order_col)

        base_stmt = (
            select(Hazard)
            .where(where_clause)
            .options(selectinload(Hazard.reporter))
            .order_by(order)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        result = await self.db.execute(base_stmt)
        hazards = result.scalars().all()

        # 4. 转换为 HazardListItem
        items = [
            HazardListItem.model_validate({
                "id": h.id,
                "title": h.title,
                "level": h.level,
                "status": h.status,
                "category": h.category,
                "location": h.location,
                "reporter_name": h.reporter.real_name if h.reporter else "未知",
                "created_at": h.created_at,
                "updated_at": h.updated_at,
            })
            for h in hazards
        ]

        # 5. 总数查询
        count_stmt = select(func.count(Hazard.id)).where(where_clause)
        count_result = await self.db.execute(count_stmt)
        total = count_result.scalar()

        return items, total

    async def get_detail(
        self, 
        hazard_id: int, 
        user_id: Optional[int] = None, 
        user_role: Optional[str] = None
    ) -> HazardDetailResponse:
        """获取隐患详情，含时间线、当前指派、最新整改/验收记录。"""
        # 1. 查询隐患（包含全部关系数据）
        stmt = (
            select(Hazard)
            .where(Hazard.id == hazard_id)
            .options(
                selectinload(Hazard.reporter),
                selectinload(Hazard.assignments).selectinload(HazardAssignment.assigner),
                selectinload(Hazard.assignments).selectinload(HazardAssignment.assignee),
                selectinload(Hazard.rectifications).selectinload(HazardRectification.user),
                selectinload(Hazard.reviews).selectinload(HazardReview.reviewer),
            )
        )
        result = await self.db.execute(stmt)
        hazard = result.scalar_one_or_none()
        if not hazard:
            raise BizException(code=4002, message="隐患不存在", http_status=404)

        # 2. 权限控制：employee 只能查看自己上报的，admin/safety_officer 可查看全部
        if user_role == "employee" and hazard.reporter_id != user_id:
            raise BizException(code=1003, message="无权查看该隐患详情", http_status=403)

        # 3. 构建时间线（按时间升序）
        timeline = []
        # 节点 1：上报
        timeline.append(TimelineItem.model_validate({
            "type": "上报",
            "operator_name": hazard.reporter.real_name,
            "content": f"{hazard.reporter.real_name} 上报了隐患",
            "timestamp": hazard.created_at,
            "extra": {"id": hazard.id, "title": hazard.title},
        }))

        assignments = sorted(hazard.assignments, key=lambda a: (a.assigned_at, a.id))
        # 节点 2：派单（取最新的 assignment）
        if assignments:
            latest_assign = assignments[-1]
            assigner_name = latest_assign.assigner.real_name if latest_assign.assigner else "未知"
            assignee_name = latest_assign.assignee.real_name if latest_assign.assignee else "未知"
            timeline.append(TimelineItem.model_validate({
                "type": "派单",
                "operator_name": assigner_name,
                "content": f"派单给 {assignee_name}",
                "timestamp": latest_assign.assigned_at,
                "extra": {"deadline": latest_assign.deadline.isoformat()},
            }))

        # 节点 3：整改（所有 rectification 按时间排序）
        for rect in sorted(hazard.rectifications, key=lambda r: r.submitted_at):
            rectifier_name = rect.user.real_name if rect.user else "未知"
            timeline.append(TimelineItem.model_validate({
                "type": "整改",
                "operator_name": rectifier_name,
                "content": "提交了整改反馈",
                "timestamp": rect.submitted_at,
                "extra": {"description": rect.description, "has_images": bool(rect.images)},
            }))

        # 节点 4：验收（所有 review 按时间排序）
        for review in sorted(hazard.reviews, key=lambda r: r.reviewed_at):
            timeline.append(TimelineItem.model_validate({
                "type": "验收",
                "operator_name": review.reviewer.real_name if review.reviewer else "未知",
                "content": "验收通过" if review.result == "approved" else "验收驳回",
                "timestamp": review.reviewed_at,
                "extra": {"result": review.result, "comment": review.comment},
            }))

        # 4. 构建 HazardResponse（核心信息）
        current_assignment = assignments[-1] if assignments else None
        current_assignee_id = current_assignment.assignee_id if current_assignment else None
        current_assignee_name = (
            current_assignment.assignee.real_name
            if current_assignment and current_assignment.assignee
            else None
        )
        current_deadline = current_assignment.deadline if current_assignment else None

        hazard_resp = HazardResponse.model_validate({
            "id": hazard.id,
            "reporter_id": hazard.reporter_id,
            "reporter_name": hazard.reporter.real_name if hazard.reporter else "未知",
            "title": hazard.title,
            "description": hazard.description,
            "level": hazard.level,
            "category": hazard.category,
            "status": hazard.status,
            "location": hazard.location,
            "images": hazard.images or [],
            "created_at": hazard.created_at,
            "updated_at": hazard.updated_at,
            "current_assignee_id": current_assignee_id,
            "current_assignee_name": current_assignee_name,
            "deadline": current_deadline,
            "version": hazard.version,
        })

        # 5. 构建 latest_rectification 和 latest_review
        latest_rect = sorted(hazard.rectifications, key=lambda r: r.submitted_at, reverse=True)[:1]
        latest_review = sorted(hazard.reviews, key=lambda r: r.reviewed_at, reverse=True)[:1]

        latest_rectification = (
            RectificationResponse.model_validate({
                "id": latest_rect[0].id,
                "description": latest_rect[0].description,
                "images": latest_rect[0].images or [],
                "submitted_at": latest_rect[0].submitted_at,
                "operator_name": latest_rect[0].user.real_name if latest_rect[0].user else "未知",
            })
            if latest_rect else None
        )

        latest_review_resp = (
            ReviewResponse.model_validate({
                "id": latest_review[0].id,
                "result": latest_review[0].result,
                "comment": latest_review[0].comment,
                "reviewed_at": latest_review[0].reviewed_at,
                "reviewer_name": latest_review[0].reviewer.real_name if latest_review[0].reviewer else "未知",
            })
            if latest_review else None
        )

        # 6. 返回完整详情
        return HazardDetailResponse(
            hazard=hazard_resp,
            timeline=timeline,
            latest_rectification=latest_rectification,
            latest_review=latest_review_resp,
            current_assignment={
                "assignee_id": current_assignee_id,
                "assignee_name": current_assignee_name,
                "deadline": current_deadline.isoformat() if current_deadline else None,
            } if current_assignee_id else None,
        )

    async def assign(
        self, 
        hazard_id: int, 
        data: HazardAssignRequest, 
        operator_id: int, 
        operator_role: str
    ) -> HazardAssignResponse:
        """派单：将隐患指派给安全员，状态从 pending 变为 processing。"""
        # 1. 查询隐患（含当前 assignment）
        stmt = select(Hazard).where(Hazard.id == hazard_id).options(
            selectinload(Hazard.assignments),
        )
        result = await self.db.execute(stmt)
        hazard = result.scalar_one_or_none()
        if not hazard:
            raise BizException(code=4002, message="隐患不存在", http_status=404)

        # 2. 权限校验（C3：收敛到统一权限矩阵）
        if not check_permission(operator_role, "hazard:assign"):
            raise BizException(code=1003, message="只有管理员或安全员可以派单", http_status=403)
        if hazard.status != "pending":
            raise BizException(code=4001, message="只有待处理状态的隐患可以派单")

        # 3. 查询 assignee 用户，校验角色
        user_result = await self.db.execute(select(User).where(User.id == data.assignee_id))
        assignee = user_result.scalar_one_or_none()
        if not assignee:
            raise BizException(code=4002, message="指定的责任人不存在", http_status=404)
        if assignee.role != "safety_officer":
            raise BizException(code=1003, message="责任人必须是安全员角色", http_status=403)

        # 4. deadline 上界校验（E11，PRD：截止时间不晚于创建时间 + 30 天）
        # 与 schema 一致：折算为 UTC 后再比较，避免带时区偏移的输入被误当墙钟时间。
        deadline_utc = (
            data.deadline.astimezone(timezone.utc).replace(tzinfo=None)
            if data.deadline.tzinfo else data.deadline
        )
        if deadline_utc > (hazard.created_at + timedelta(days=30)):
            raise BizException(
                code=1001,
                message="截止时间不能超过隐患创建时间 30 天，请重新设置",
            )

        # 5. 创建 HazardAssignment
        assignment = HazardAssignment(
            hazard_id=hazard_id,
            assigner_id=operator_id,
            assignee_id=data.assignee_id,
            deadline=data.deadline,
        )
        self.db.add(assignment)

        # 6. 更新隐患状态
        hazard.status = "processing"

        # E1：通知责任人「收到整改任务」
        await notify_user(
            self.db,
            user_id=data.assignee_id,
            type="hazard_assign",
            title="新的隐患整改任务",
            content=f"您被指派整改隐患「{hazard.title}」，请于 {data.deadline.strftime('%Y-%m-%d %H:%M')} 前完成整改。",
            related_type="hazard",
            related_id=hazard_id,
        )

        await self._commit_with_lock()

        # 7. 返回派单结果
        return HazardAssignResponse(
            hazard_id=hazard_id,
            assignee_id=data.assignee_id,
            deadline=data.deadline,
            message="派单成功",
        )

    async def rectify(
        self, 
        hazard_id: int, 
        data: RectificationSubmitRequest, 
        operator_id: int
    ) -> HazardRectification:
        """整改反馈：责任人提交整改措施，状态从 processing/rejected 变为 reviewing。"""
        # 1. 查询隐患及全部 assignment（selectinload 不支持 limit，加载全部后取最新）
        stmt = (
            select(Hazard)
            .where(Hazard.id == hazard_id)
            .options(
                selectinload(Hazard.assignments),
            )
        )
        result = await self.db.execute(stmt)
        hazard = result.scalar_one_or_none()
        if not hazard:
            raise BizException(code=4002, message="隐患不存在", http_status=404)

        # 2. 校验状态允许整改（未派单/已闭环等状态禁止整改 → 4001）
        if hazard.status not in ("processing", "rejected"):
            raise BizException(code=4001, message="当前状态不允许整改反馈")

        # 3. 校验当前责任人（取最新一条 assignment）
        latest_assignment = max(
            hazard.assignments,
            key=lambda assignment: (assignment.assigned_at, assignment.id),
            default=None,
        )
        if not latest_assignment or latest_assignment.assignee_id != operator_id:
            raise BizException(code=4003, message="您不是该隐患的责任人", http_status=403)

        # 4. 创建整改记录
        rectification = HazardRectification(
            hazard_id=hazard_id,
            user_id=operator_id,
            description=data.description,
            images=data.images or [],
        )
        self.db.add(rectification)

        # 5. 更新隐患状态
        hazard.status = "reviewing"

        # E1：通知上报人「整改已提交，待验收」
        await notify_user(
            self.db,
            user_id=hazard.reporter_id,
            type="hazard_rectify",
            title="整改反馈已提交",
            content=f"隐患「{hazard.title}」已提交整改反馈，等待验收。",
            related_type="hazard",
            related_id=hazard_id,
        )

        await self._commit_with_lock()
        await self.db.refresh(rectification)  # 回填 id / submitted_at

        return rectification

    async def review(
        self, 
        hazard_id: int, 
        data: ReviewSubmitRequest, 
        operator_id: int, 
        operator_role: str
    ) -> ReviewResponse:
        """验收：审核人通过/驳回整改，状态从 reviewing 变为 closed/rejected。"""
        # 1. 查询隐患（含派单关系，通知责任人需取最新 assignee）
        stmt = select(Hazard).where(Hazard.id == hazard_id).options(
            selectinload(Hazard.assignments),
        )
        result = await self.db.execute(stmt)
        hazard = result.scalar_one_or_none()
        if not hazard:
            raise BizException(code=4002, message="隐患不存在", http_status=404)

        # 2. 权限校验（C3：收敛到统一权限矩阵）
        if not check_permission(operator_role, "hazard:review"):
            raise BizException(code=1003, message="只有管理员或安全员可以验收", http_status=403)
        if hazard.status != "reviewing":
            raise BizException(code=4001, message="只有待验收状态的隐患可以验收")

        # 3. 职责分离（SoD）：该隐患当前责任人不允许验收自己整改的单，
        #    避免「既当运动员又当裁判」失去监督意义（与 rectify 的 assignee 身份校验口径一致）。
        latest_assignment = max(
            hazard.assignments,
            key=lambda assignment: (assignment.assigned_at, assignment.id),
            default=None,
        )
        if latest_assignment and latest_assignment.assignee_id == operator_id:
            raise BizException(
                code=1003,
                message="您是该隐患的责任人，不能验收自己整改的隐患",
                http_status=403,
            )

        # 4. 查询审核人姓名
        user_result = await self.db.execute(select(User).where(User.id == operator_id))
        reviewer = user_result.scalar_one()

        # 5. 兜底校验（E12）：绕过 schema 的调用方，驳回必须有驳回原因
        if data.result == "rejected" and not (data.comment or "").strip():
            raise BizException(
                code=1001,
                message="驳回时必须填写驳回原因，便于整改人了解问题",
            )

        # 6. 创建验收记录
        review = HazardReview(
            hazard_id=hazard_id,
            reviewer_id=operator_id,
            result=data.result,
            comment=data.comment,
        )
        self.db.add(review)

        # 7. 更新隐患状态
        if data.result == "approved":
            hazard.status = "closed"
        else:  # rejected
            hazard.status = "rejected"

        # E1：验收结果通知——驳回通知责任人（需重新整改），
        # 通过则同时通知上报人（隐患已闭环）。latest_assignment 已在步骤 3 计算。
        if data.result == "rejected" and latest_assignment is not None:
            await notify_user(
                self.db,
                user_id=latest_assignment.assignee_id,
                type="hazard_review",
                title="整改被驳回",
                content=f"隐患「{hazard.title}」整改被驳回：{data.comment or '未填写原因'}，请重新整改。",
                related_type="hazard",
                related_id=hazard_id,
            )
        if data.result == "approved":
            await notify_user(
                self.db,
                user_id=hazard.reporter_id,
                type="hazard_review",
                title="隐患已闭环",
                content=f"隐患「{hazard.title}」已验收通过，整改闭环完成。",
                related_type="hazard",
                related_id=hazard_id,
            )

        await self._commit_with_lock()
        await self.db.refresh(review)  # 回填 id / reviewed_at

        # 8. 返回验收结果
        return ReviewResponse.model_validate({
            "id": review.id,
            "result": review.result,
            "comment": review.comment,
            "reviewed_at": review.reviewed_at,
            "reviewer_name": reviewer.real_name,
        })

    async def get_stats(self) -> StatsResponse:
        """获取隐患统计数据：按等级/状态分布、整改率、月度趋势。"""
        # 1. 按等级分布（补全全部枚举，缺失的记 0）
        stmt = select(Hazard.level, func.count(Hazard.id)).group_by(Hazard.level)
        result = await self.db.execute(stmt)
        by_level = {level.value: 0 for level in HazardLevel}
        by_level.update({row[0]: row[1] for row in result.all()})

        # 2. 按状态分布（补全全部枚举，缺失的记 0）
        stmt = select(Hazard.status, func.count(Hazard.id)).group_by(Hazard.status)
        result = await self.db.execute(stmt)
        by_status = {s.value: 0 for s in HazardStatus}
        by_status.update({row[0]: row[1] for row in result.all()})

        # 3. 整改率
        total_result = await self.db.execute(select(func.count(Hazard.id)))
        total = total_result.scalar() or 0
        closed_result = await self.db.execute(select(func.count(Hazard.id)).where(Hazard.status == "closed"))
        closed = closed_result.scalar() or 0
        rectification_rate = round(closed / total, 2) if total > 0 else 0.0

        # 4. 月度趋势（近 6 个月）
        monthly_trend = []
        for i in range(6):
            month_start = (datetime.now() - relativedelta(months=i)).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            month_end = month_start + relativedelta(months=1)

            month_label = month_start.strftime("%Y-%m")

            # 当月创建总数
            total_stmt = select(func.count(Hazard.id)).where(
                and_(
                    Hazard.created_at >= month_start,
                    Hazard.created_at < month_end,
                )
            )
            total_res = await self.db.execute(total_stmt)
            month_total = total_res.scalar() or 0

            # 当月闭环数
            closed_stmt = select(func.count(Hazard.id)).where(
                and_(
                    Hazard.status == "closed",
                    Hazard.updated_at >= month_start,
                    Hazard.updated_at < month_end,
                )
            )
            closed_res = await self.db.execute(closed_stmt)
            month_closed = closed_res.scalar() or 0

            monthly_trend.append(MonthlyTrendItem(
                month=month_label,
                total=month_total,
                closed=month_closed,
            ))

        monthly_trend.reverse()  # 从最早月份到当前月份

        # 5. 返回统计数据
        return StatsResponse(
            by_level=by_level,
            by_status=by_status,
            rectification_rate=rectification_rate,
            monthly_trend=monthly_trend,
        )


# ---- 依赖注入 ----
async def get_hazard_service(db: AsyncSession = Depends(get_db)) -> HazardService:
    """HazardService 依赖注入工厂函数（依赖 get_db 获取数据库会话）。"""
    return HazardService(db)
