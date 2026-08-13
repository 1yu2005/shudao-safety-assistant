"""
隐患管理 API 路由（H01-H07）— 隐患上报、列表、详情、派单、整改、验收、统计分析。

职责：仅做三件事：① 参数校验（FastAPI 自动）② 调用 Service ③ 返回 Response。
禁止在路由层写 ORM 查询、业务判断、状态校验。

说明：所有端点返回统一响应格式 {code, message, data}，由 success_response() 封装。
因此这里【不声明 response_model】，否则 FastAPI 会拿 data 内部结构去校验整个响应体。
"""
from fastapi import APIRouter, Depends, Query, status

from app.core.deps import get_current_user, require_role
from app.core.response import success_response
from app.models.user import User
from app.schemas.hazard import (
    HazardCreate,
    HazardResponse,
    HazardListQuery,
    HazardAssignRequest,
    RectificationSubmitRequest,
    RectificationResponse,
    ReviewSubmitRequest,
)
from app.services.hazard_service import get_hazard_service, HazardService

router = APIRouter()


# H01：隐患上报
@router.post("", status_code=status.HTTP_201_CREATED, summary="隐患上报")
async def create_hazard(
    data: HazardCreate,
    service: HazardService = Depends(get_hazard_service),
    current_user: User = Depends(require_role("admin", "safety_officer")),
):
    """
    所有已登录用户可上报隐患，Service 层创建隐患记录，状态为 'pending'。
    """
    hazard = await service.create(data, reporter_id=current_user.id)
    # create 返回 Hazard ORM，缺少 reporter_name / current_assignee 等联表字段，需显式构造响应
    resp = HazardResponse(
        id=hazard.id,
        reporter_id=hazard.reporter_id,
        reporter_name=current_user.real_name,
        title=hazard.title,
        description=hazard.description,
        level=hazard.level,
        category=hazard.category,
        status=hazard.status,
        location=hazard.location,
        images=hazard.images or [],
        created_at=hazard.created_at,
        updated_at=hazard.updated_at,
        current_assignee_id=None,
        current_assignee_name=None,
        deadline=None,
    )
    return success_response(data=resp.model_dump())


# H02：隐患列表（分页+筛选+排序）
@router.get("", summary="隐患列表（分页+筛选+权限）")
async def list_hazards(
    status: str | None = Query(None, description="隐患状态"),
    level: str | None = Query(None, description="隐患等级"),
    category: str | None = Query(None, description="隐患类别"),
    keyword: str | None = Query(None, description="关键词搜索"),
    start_date: str | None = Query(None, description="开始日期"),
    end_date: str | None = Query(None, description="结束日期"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=50, description="每页数量"),
    sort_by: str = Query("created_at", description="排序字段（created_at/updated_at/level）"),
    sort_order: str = Query("desc", description="排序方向（asc/desc）"),
    service: HazardService = Depends(get_hazard_service),
    current_user: User = Depends(get_current_user),
):
    """
    分页查询隐患列表，支持状态/等级/类别/关键词筛选，RBAC 权限控制（admin/safety_officer 全部，employee 只看自己的）。
    """
    query = HazardListQuery(
        status=status,
        level=level,
        category=category,
        keyword=keyword,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )

    items, total = await service.list_paginated(
        query=query,
        user_id=current_user.id,
        user_role=current_user.role,
    )

    return success_response(data={
        "items": [item.model_dump() for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    })


# H07：统计分析（注意：/stats 必须注册在 /{hazard_id} 之前，否则会被路径参数路由拦截）
@router.get("/stats", summary="统计分析")
async def get_hazard_stats(
    service: HazardService = Depends(get_hazard_service),
    current_user: User = Depends(get_current_user),
):
    """
    获取隐患统计数据：按等级/状态分布、整改率、近 6 月趋势。
    """
    stats = await service.get_stats()
    return success_response(data=stats.model_dump())


# H03：隐患详情（含时间线）
@router.get("/{hazard_id}", summary="隐患详情（含时间线）")
async def get_hazard_detail(
    hazard_id: int,
    service: HazardService = Depends(get_hazard_service),
    current_user: User = Depends(get_current_user),
):
    """
    获取隐患详情及时间线，RBAC 权限控制（admin/safety_officer 全部，employee 只看自己的）。
    """
    detail = await service.get_detail(
        hazard_id,
        user_id=current_user.id,
        user_role=current_user.role,
    )
    return success_response(data=detail.model_dump())


# H04：派单
@router.post("/{hazard_id}/assign", summary="派单")
async def assign_hazard(
    hazard_id: int,
    data: HazardAssignRequest,
    service: HazardService = Depends(get_hazard_service),
    current_user: User = Depends(get_current_user),
):
    """
    仅 admin/safety_officer 可派单，将隐患指派给安全员，状态从 pending 变为 processing。
    """
    result = await service.assign(
        hazard_id=hazard_id,
        data=data,
        operator_id=current_user.id,
        operator_role=current_user.role,
    )
    return success_response(data=result.model_dump())


# H05：整改反馈
@router.post("/{hazard_id}/rectify", summary="整改反馈")
async def rectify_hazard(
    hazard_id: int,
    data: RectificationSubmitRequest,
    service: HazardService = Depends(get_hazard_service),
    current_user: User = Depends(get_current_user),
):
    """
    只有当前指派的责任人可提交整改反馈，状态从 processing/rejected 变为 reviewing。
    """
    rectification = await service.rectify(
        hazard_id=hazard_id,
        data=data,
        operator_id=current_user.id,
    )
    # rectify 返回 HazardRectification ORM，缺少 operator_name 联表字段，需显式构造
    resp = RectificationResponse(
        id=rectification.id,
        description=rectification.description,
        images=rectification.images or [],
        submitted_at=rectification.submitted_at,
        operator_name=current_user.real_name,
    )
    return success_response(data=resp.model_dump())


# H06：验收（通过/驳回）
@router.post("/{hazard_id}/review", summary="验收（通过/驳回）")
async def review_hazard(
    hazard_id: int,
    data: ReviewSubmitRequest,
    service: HazardService = Depends(get_hazard_service),
    current_user: User = Depends(get_current_user),
):
    """
    仅 admin/safety_officer 可验收，状态从 reviewing 变为 closed/rejected，驳回后可重新整改。
    """
    result = await service.review(
        hazard_id=hazard_id,
        data=data,
        operator_id=current_user.id,
        operator_role=current_user.role,
    )
    return success_response(data=result.model_dump())
