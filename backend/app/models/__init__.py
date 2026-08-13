"""models 包：SQLAlchemy ORM 模型。

统一在此处导入并导出所有模型，使 Alembic autogenerate 能通过
Base.metadata 发现全部表结构。当前包含 users 表 + 隐患相关 4 张表。
"""
from app.models.user import User  # noqa: F401
from app.models.hazard import (  # noqa: F401
    Hazard,
    HazardAssignment,
    HazardRectification,
    HazardReview,
)

__all__ = [
    "User",
    "Hazard",
    "HazardAssignment",
    "HazardRectification",
    "HazardReview",
]
