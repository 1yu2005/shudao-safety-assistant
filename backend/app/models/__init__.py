"""models 包：SQLAlchemy ORM 模型。

统一在此处导入并导出所有模型，使 Alembic autogenerate 能通过
Base.metadata 发现全部表结构。当前仅 users 表，Day 3 起新增隐患相关模型。
"""
from app.models.user import User  # noqa: F401

__all__ = ["User"]
