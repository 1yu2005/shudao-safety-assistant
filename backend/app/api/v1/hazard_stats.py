"""
数据看板统计 API 路由（Day 5 阶段二：5.2，5 个统计端点）。

/overview | /trend | /by-department | /by-location | /category-distribution
路径说明：本模块注册在 hazards.router 之前（见 main.py），避免被
hazards.py 的动态段 /{hazard_id} 吞掉（hazards.py 内部 H07 /stats 同理）。

职责：仅做参数校验 + 调用 Service + 返回 Response。
所有端点返回统一格式 {code, message, data}（success_response 封装）。
"""
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query

from app.core.deps import get_current_user
from app.core.response import success_response
from app.models.user import User
from app.services.hazard_stats_service import get_hazard_stats_service, HazardStatsService

router = APIRouter()


# 看板总览
@router.get("/stats/overview", summary="看板总览")
async def stats_overview(
    service: HazardStatsService = Depends(get_hazard_stats_service),
    current_user: User = Depends(get_current_user),
):
    """总览：隐患总数 + 状态/等级/分类分布（权限过滤：employee 仅本人数据）。"""
    data = await service.get_overview(current_user.id, current_user.role)
    return success_response(data=data.model_dump())


# 上报/闭环趋势
@router.get("/stats/trend", summary="上报/闭环趋势")
async def stats_trend(
    start_date: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD（默认 30 天前）"),
    end_date: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD（默认今天）"),
    granularity: Literal["day", "week", "month"] = Query("month", description="粒度：day/week/month"),
    service: HazardStatsService = Depends(get_hazard_stats_service),
    current_user: User = Depends(get_current_user),
):
    """上报/闭环趋势（reported 按创建时间，closed 按闭环时间）。"""
    data = await service.get_trend(
        start_date=start_date,
        end_date=end_date,
        granularity=granularity,
        user_id=current_user.id,
        user_role=current_user.role,
    )
    return success_response(data=data.model_dump())


# 按部门统计
@router.get("/stats/by-department", summary="按部门统计")
async def stats_by_department(
    service: HazardStatsService = Depends(get_hazard_stats_service),
    current_user: User = Depends(get_current_user),
):
    """按上报人部门分组统计隐患数量。"""
    data = await service.get_by_department(current_user.id, current_user.role)
    return success_response(data=data.model_dump())


# 按地点统计
@router.get("/stats/by-location", summary="按地点统计")
async def stats_by_location(
    service: HazardStatsService = Depends(get_hazard_stats_service),
    current_user: User = Depends(get_current_user),
):
    """按隐患地点分组统计。"""
    data = await service.get_by_location(current_user.id, current_user.role)
    return success_response(data=data.model_dump())


# 分类占比
@router.get("/stats/category-distribution", summary="分类占比")
async def stats_category_distribution(
    service: HazardStatsService = Depends(get_hazard_stats_service),
    current_user: User = Depends(get_current_user),
):
    """隐患分类占比（人/物/环境/管理），补全全部枚举、缺失记 0。"""
    data = await service.get_category_distribution(current_user.id, current_user.role)
    return success_response(data=data.model_dump())
