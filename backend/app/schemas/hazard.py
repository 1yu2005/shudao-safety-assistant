"""
隐患 Pydantic Schema 定义。

包含：
- 枚举类：HazardLevel / HazardCategory / HazardStatus
- 请求 Schema：HazardCreate / HazardAssignRequest / RectificationSubmitRequest / ReviewSubmitRequest / HazardListQuery
- 响应 Schema：HazardListItem / HazardResponse / TimelineItem / RectificationResponse / ReviewResponse / HazardDetailResponse / HazardAssignResponse / StatsResponse

所有响应 Schema 使用 model_config = {"from_attributes": True}，支持从 SQLAlchemy ORM 对象直接序列化。
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class HazardLevel(str, Enum):
    """隐患等级枚举。"""
    critical = "critical"  # 重大隐患
    major = "major"  # 较大隐患
    minor = "minor"  # 一般隐患
    slight = "slight"  # 轻微隐患


class HazardCategory(str, Enum):
    """隐患类别枚举。"""
    human = "human"  # 人的不安全行为
    object = "object"  # 物的不安全状态
    environment = "environment"  # 环境的不安全因素
    management = "management"  # 管理缺陷


class HazardStatus(str, Enum):
    """隐患状态枚举。"""
    pending = "pending"  # 待处理
    processing = "processing"  # 处理中
    reviewing = "reviewing"  # 待验收
    closed = "closed"  # 已闭环
    rejected = "rejected"  # 已驳回


class HazardCreate(BaseModel):
    """上报隐患请求 Schema。"""
    title: str = Field(..., min_length=2, max_length=200, description="隐患标题")
    description: str = Field(..., min_length=10, description="隐患详细描述")
    level: HazardLevel
    category: HazardCategory
    location: Optional[str] = Field(None, max_length=200, description="位置描述（选填）")
    images: Optional[List[str]] = Field(None, description="图片 URL 列表（上报时可选）")

    @field_validator("title")
    @classmethod
    def title_strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("description")
    @classmethod
    def description_strip(cls, v: str) -> str:
        return v.strip()


class HazardAssignRequest(BaseModel):
    """派单请求 Schema。"""
    assignee_id: int = Field(..., gt=0, description="责任人用户 ID")
    deadline: datetime = Field(..., description="整改截止日期")

    @field_validator("deadline")
    @classmethod
    def deadline_must_be_future(cls, v: datetime) -> datetime:
        # G6：统一折算为 UTC 后比较，避免带时区偏移的输入被误当墙钟时间。
        # naive 输入按 UTC 处理（前端 toISOString() 已传 UTC）。
        v_utc = v.astimezone(timezone.utc).replace(tzinfo=None) if v.tzinfo else v
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        if v_utc <= now_utc:
            raise ValueError("截止日期必须晚于当前时间")
        return v


class RectificationSubmitRequest(BaseModel):
    """整改反馈请求 Schema。"""
    description: str = Field(..., min_length=10, description="整改措施描述")
    images: Optional[List[str]] = Field(None, description="整改后图片 URL 列表（可选）")

    @field_validator("description")
    @classmethod
    def description_strip(cls, v: str) -> str:
        return v.strip()


class ReviewSubmitRequest(BaseModel):
    """验收请求 Schema。"""
    result: str = Field(..., description="验收结果：approved / rejected")
    comment: Optional[str] = Field(None, description="审核意见（驳回时必填）")

    @field_validator("result")
    @classmethod
    def result_must_be_valid(cls, v: str) -> str:
        if v not in ("approved", "rejected"):
            raise ValueError("result 必须是 approved 或 rejected")
        return v

    @field_validator("comment")
    @classmethod
    def comment_strip(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if v else v

    @model_validator(mode="after")
    def _reject_requires_comment(self) -> "ReviewSubmitRequest":
        """E12：驳回时必须填写原因，便于整改人了解驳回理由（422）。"""
        if self.result == "rejected" and not self.comment:
            raise ValueError("驳回时必须填写驳回原因")
        if self.comment and len(self.comment) < 2:
            raise ValueError("驳回原因至少 2 个字符")
        return self


class HazardListQuery(BaseModel):
    """隐患列表查询参数 Schema。"""
    status: Optional[HazardStatus] = None
    level: Optional[HazardLevel] = None
    category: Optional[HazardCategory] = None
    keyword: Optional[str] = Field(None, max_length=100, description="模糊搜索标题和描述")
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    page: int = Field(1, ge=1, description="页码")
    page_size: int = Field(20, ge=1, le=50, description="每页数量")
    sort_by: Optional[str] = Field("created_at", description="排序字段：created_at/updated_at/level")
    sort_order: Optional[str] = Field("desc", description="排序方向：asc/desc")

    @field_validator("keyword")
    @classmethod
    def keyword_strip(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if v else v

    @field_validator("sort_by")
    @classmethod
    def sort_by_valid(cls, v: Optional[str]) -> Optional[str]:
        if v and v not in ("created_at", "updated_at", "level"):
            raise ValueError("sort_by 必须是 created_at, updated_at 或 level")
        return v

    @field_validator("sort_order")
    @classmethod
    def sort_order_valid(cls, v: Optional[str]) -> Optional[str]:
        if v and v not in ("asc", "desc"):
            raise ValueError("sort_order 必须是 asc 或 desc")
        return v


class HazardListItem(BaseModel):
    """隐患列表项（精简版）响应 Schema。"""
    id: int
    title: str
    level: HazardLevel
    status: HazardStatus
    category: HazardCategory
    location: Optional[str]
    reporter_name: str  # 联表字段：上报人真实姓名
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class HazardResponse(BaseModel):
    """隐患详情核心信息响应 Schema。"""
    id: int
    reporter_id: int
    reporter_name: str  # 联表字段
    title: str
    description: str
    level: HazardLevel
    category: HazardCategory
    status: HazardStatus
    location: Optional[str]
    images: List[str]  # 默认 []
    created_at: datetime
    updated_at: datetime
    current_assignee_id: Optional[int]  # 当前指派的责任人 ID（如有）
    current_assignee_name: Optional[str]  # 当前责任人姓名
    deadline: Optional[datetime]  # 当前派单的截止日期
    version: Optional[int] = 1  # G8：乐观锁版本号（详情返回给前端感知并发冲突）

    model_config = {"from_attributes": True}


class TimelineItem(BaseModel):
    """时间线节点响应 Schema。"""
    type: str  # 上报 / 派单 / 整改 / 验收
    operator_name: str  # 操作人姓名
    content: str  # 时间线展示文字
    timestamp: datetime  # 操作时间
    extra: Optional[Dict[str, Any]] = None  # 附加信息：如 deadline, result, comment 等

    model_config = {"from_attributes": True}


class RectificationResponse(BaseModel):
    """整改记录响应 Schema。"""
    id: int
    description: str
    images: List[str]
    submitted_at: datetime
    operator_name: str  # 提交人姓名

    model_config = {"from_attributes": True}


class ReviewResponse(BaseModel):
    """验收记录响应 Schema。"""
    id: int
    result: str  # approved / rejected
    comment: Optional[str]
    reviewed_at: datetime
    reviewer_name: str  # 审核人姓名

    model_config = {"from_attributes": True}


class HazardDetailResponse(BaseModel):
    """隐患详情完整封装响应 Schema。"""
    hazard: HazardResponse
    timeline: List[TimelineItem]
    latest_rectification: Optional[RectificationResponse]
    latest_review: Optional[ReviewResponse]
    current_assignment: Optional[Dict[str, Any]]  # {assignee_id, assignee_name, deadline}

    model_config = {"from_attributes": True}


class HazardAssignResponse(BaseModel):
    """派单成功返回响应 Schema。"""
    hazard_id: int
    assignee_id: int
    deadline: datetime
    message: str = "派单成功"

    model_config = {"from_attributes": True}


class MonthlyTrendItem(BaseModel):
    """月度趋势项响应 Schema。"""
    month: str  # "2026-08" 格式
    total: int
    closed: int

    model_config = {"from_attributes": True}


class StatsResponse(BaseModel):
    """统计数据响应 Schema（H07，Day 3 保留兼容）。"""
    by_level: Dict[str, int]  # {"critical": 5, "major": 12, "minor": 30, "slight": 18}
    by_status: Dict[str, int]  # {"pending": 8, "processing": 15, "reviewing": 10, "closed": 32, "rejected": 3}
    rectification_rate: float  # 0.0 ~ 1.0，整改率 = closed / total
    monthly_trend: List[MonthlyTrendItem]  # 近 6 个月趋势

    model_config = {"from_attributes": True}


class StatsOverview(BaseModel):
    """看板总览响应 Schema（5.2 新增端点 /stats/overview）。"""
    total: int  # 隐患总数
    by_status: Dict[str, int]  # 按状态分布（补全全部枚举，缺失记 0）
    by_level: Dict[str, int]  # 按等级分布（补全全部枚举，缺失记 0）
    by_category: Dict[str, int]  # 按分类分布（补全全部枚举，缺失记 0）

    model_config = {"from_attributes": True}


class StatsTrendItem(BaseModel):
    """趋势图单点响应 Schema（5.2 新增端点 /stats/trend）。"""
    period: str  # 区间标识：day="2026-08-15" / week="2026-W33" / month="2026-08"
    reported: int  # 区间内创建数（按 created_at 落区间）
    closed: int  # 区间内闭环数（按 updated_at 落区间且 status=closed）

    model_config = {"from_attributes": True}


class StatsTrend(BaseModel):
    """上报/闭环趋势响应 Schema。"""
    data: List[StatsTrendItem]

    model_config = {"from_attributes": True}


class StatsGroupItem(BaseModel):
    """分组统计单项响应 Schema（by-department / by-location / category-distribution 通用）。"""
    name: str  # 分组名（部门/地点/分类），空值记「未填写」
    count: int

    model_config = {"from_attributes": True}


class StatsGroup(BaseModel):
    """分组统计响应 Schema。"""
    data: List[StatsGroupItem]

    model_config = {"from_attributes": True}
