"""models 包：SQLAlchemy ORM 模型。

统一在此处导入并导出所有模型，使 Alembic autogenerate 能通过
Base.metadata 发现全部表结构。当前包含 users 表 + 隐患相关 4 张表
+ AI 对话 2 张表 + PPT 项目 1 张表 + 审计日志 1 张表。
"""
from app.models.audit_log import AuditLog  # noqa: F401
from app.models.chat import ChatMessage, ChatSession, ChatShare  # noqa: F401
from app.models.hazard import (  # noqa: F401
    Hazard,
    HazardAssignment,
    HazardRectification,
    HazardReview,
)
from app.models.knowledge_document import KnowledgeDocument  # noqa: F401
from app.models.llm_call_log import LlmCallLog  # noqa: F401
from app.models.notification import Notification  # noqa: F401
from app.models.password_reset_token import PasswordResetToken  # noqa: F401
from app.models.ppt import PptProject  # noqa: F401
from app.models.ppt_template import PptTemplate  # noqa: F401
from app.models.user import User  # noqa: F401

__all__ = [
    "User",
    "Hazard",
    "HazardAssignment",
    "HazardRectification",
    "HazardReview",
    "ChatSession",
    "ChatMessage",
    "PptProject",
    "AuditLog",
    "Notification",
    "PasswordResetToken",
    "KnowledgeDocument",
    "PptTemplate",
    "LlmCallLog",
]
