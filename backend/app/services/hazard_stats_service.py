"""
隐患统计 Service 层（Day 5 阶段二：数据看板 5.2）。

职责：为看板提供 5 个统计聚合：
- get_overview: 总览（total + by_status + by_level + by_category）
- get_trend: 上报/闭环趋势（granularity=day/week/month）
- get_by_department / get_by_location: 分组统计
- get_category_distribution: 分类占比

权限口径：admin/safety_officer 看全局；employee 只看自己上报的（reporter_id = 当前用户）。
聚合均在 SQL 层完成（func.count + group_by），Python 层只做枚举补全与格式化。
"""
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import Depends
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.hazard import Hazard
from app.models.user import User
from app.schemas.hazard import (
    HazardCategory,
    HazardLevel,
    HazardStatus,
    StatsGroup,
    StatsGroupItem,
    StatsOverview,
    StatsTrend,
    StatsTrendItem,
)


class HazardStatsService:
    """数据看板统计服务类。"""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ---- 权限过滤 ----
    def _scope(self, user_id: int, user_role: str) -> List:
        """返回权限过滤条件：employee 只看自己上报的，其余角色看全局。"""
        return [Hazard.reporter_id == user_id] if user_role == "employee" else []

    # ---- 1. 总览 ----
    async def get_overview(self, user_id: int, user_role: str) -> StatsOverview:
        """总览：总数 + 状态/等级/分类分布（补全全部枚举，缺失记 0）。"""
        scope = self._scope(user_id, user_role)

        # 总数
        total_stmt = select(func.count(Hazard.id)).where(*scope)
        total = (await self.db.execute(total_stmt)).scalar() or 0

        # 按状态分布
        by_status = {s.value: 0 for s in HazardStatus}
        stmt = (
            select(Hazard.status, func.count(Hazard.id))
            .where(*scope).group_by(Hazard.status)
        )
        by_status.update({row[0]: row[1] for row in (await self.db.execute(stmt)).all()})

        # 按等级分布
        by_level = {lv.value: 0 for lv in HazardLevel}
        stmt = (
            select(Hazard.level, func.count(Hazard.id))
            .where(*scope).group_by(Hazard.level)
        )
        by_level.update({row[0]: row[1] for row in (await self.db.execute(stmt)).all()})

        # 按分类分布
        by_category = {c.value: 0 for c in HazardCategory}
        stmt = (
            select(Hazard.category, func.count(Hazard.id))
            .where(*scope).group_by(Hazard.category)
        )
        by_category.update({row[0]: row[1] for row in (await self.db.execute(stmt)).all()})

        return StatsOverview(
            total=total,
            by_status=by_status,
            by_level=by_level,
            by_category=by_category,
        )

    # ---- 2. 趋势 ----
    async def get_trend(
        self,
        start_date: Optional[str],
        end_date: Optional[str],
        granularity: str,
        user_id: int,
        user_role: str,
    ) -> StatsTrend:
        """上报/闭环趋势。

        reported 按 created_at 落区间；closed 按 updated_at 落区间且 status=closed
        （与 H07 get_stats 的 monthly_trend 口径一致）。
        granularity: day → 2026-08-15 / week(ISO) → 2026-W33 / month → 2026-08
        """
        scope = self._scope(user_id, user_role)

        # 日期区间（默认近 30 天；end 取次日零点以含当天）
        start = (
            datetime.strptime(start_date, "%Y-%m-%d") if start_date
            else datetime.now() - timedelta(days=30)
        )
        end = (
            datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1) if end_date
            else datetime.now() + timedelta(days=1)
        )

        # MySQL DATE_FORMAT 格式化串（week 用 ISO 年-周）
        # %v 是周一作首日的 ISO 周号，对应年份必须用 %X；%x 是周日作首日，跨年时会错位一周
        fmt = {
            "day": "%Y-%m-%d",
            "week": "%X-W%v",
            "month": "%Y-%m",
        }.get(granularity, "%Y-%m")

        # 区间内创建数（reported）
        reported_stmt = (
            select(func.date_format(Hazard.created_at, fmt), func.count(Hazard.id))
            .where(and_(
                Hazard.created_at >= start,
                Hazard.created_at < end,
                *scope,
            ))
            .group_by(func.date_format(Hazard.created_at, fmt))
        )
        reported_map = {
            str(r[0]): r[1] for r in (await self.db.execute(reported_stmt)).all()
        }

        # 区间内闭环数（closed，按 updated_at 落区间）
        closed_stmt = (
            select(func.date_format(Hazard.updated_at, fmt), func.count(Hazard.id))
            .where(and_(
                Hazard.status == HazardStatus.closed.value,
                Hazard.updated_at >= start,
                Hazard.updated_at < end,
                *scope,
            ))
            .group_by(func.date_format(Hazard.updated_at, fmt))
        )
        closed_map = {
            str(r[0]): r[1] for r in (await self.db.execute(closed_stmt)).all()
        }

        # 合并并按区间排序
        periods = sorted(set(reported_map) | set(closed_map))
        data = [
            StatsTrendItem(
                period=p,
                reported=reported_map.get(p, 0),
                closed=closed_map.get(p, 0),
            )
            for p in periods
        ]
        return StatsTrend(data=data)

    # ---- 3. 按部门 ----
    async def get_by_department(self, user_id: int, user_role: str) -> StatsGroup:
        """按上报人部门分组统计，department 为空记「未填写」。"""
        scope = self._scope(user_id, user_role)
        stmt = (
            select(User.department, func.count(Hazard.id))
            .join(User, Hazard.reporter_id == User.id)
            .where(*scope)
            .group_by(User.department)
        )
        rows = (await self.db.execute(stmt)).all()
        data = [
            StatsGroupItem(
                name=row[0] if row[0] else "未填写",
                count=row[1],
            )
            for row in rows
        ]
        data.sort(key=lambda x: x.count, reverse=True)
        return StatsGroup(data=data)

    # ---- 4. 按地点 ----
    async def get_by_location(self, user_id: int, user_role: str) -> StatsGroup:
        """按隐患地点分组统计，location 为空记「未填写」。"""
        scope = self._scope(user_id, user_role)
        stmt = (
            select(Hazard.location, func.count(Hazard.id))
            .where(*scope)
            .group_by(Hazard.location)
        )
        rows = (await self.db.execute(stmt)).all()
        data = [
            StatsGroupItem(
                name=row[0] if row[0] else "未填写",
                count=row[1],
            )
            for row in rows
        ]
        data.sort(key=lambda x: x.count, reverse=True)
        return StatsGroup(data=data)

    # ---- 5. 分类占比 ----
    async def get_category_distribution(self, user_id: int, user_role: str) -> StatsGroup:
        """按隐患分类占比（人/物/环境/管理），补全全部枚举、缺失记 0。"""
        scope = self._scope(user_id, user_role)
        stmt = (
            select(Hazard.category, func.count(Hazard.id))
            .where(*scope)
            .group_by(Hazard.category)
        )
        count_map = {row[0]: row[1] for row in (await self.db.execute(stmt)).all()}

        # 中文显示名（图表轴标签直接使用）
        name_map = {
            HazardCategory.human.value: "人的不安全行为",
            HazardCategory.object.value: "物的不安全状态",
            HazardCategory.environment.value: "环境的不安全因素",
            HazardCategory.management.value: "管理缺陷",
        }
        data = [
            StatsGroupItem(
                name=name_map.get(c.value, c.value),
                count=count_map.get(c.value, 0),
            )
            for c in HazardCategory
        ]
        return StatsGroup(data=data)


# ---- 依赖注入 ----
async def get_hazard_stats_service(db: AsyncSession = Depends(get_db)) -> HazardStatsService:
    """HazardStatsService 依赖注入工厂函数。"""
    return HazardStatsService(db)
