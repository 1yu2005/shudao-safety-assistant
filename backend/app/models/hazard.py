"""
隐患相关数据模型（4 张表）。

包含：
- Hazard: 隐患主表
- HazardAssignment: 隐患派单表
- HazardRectification: 整改反馈表
- HazardReview: 验收表

所有模型使用 SQLAlchemy 2.0 新式 Mapped[] + mapped_column() 写法，
JSON 字段使用 mapped_column("JSON")，关系声明使用字符串外键引用。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Hazard(Base):
    """隐患主表：存储隐患的基本信息和状态。"""

    __tablename__ = "hazards"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    reporter_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True, comment="上报人 ID"
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, comment="隐患标题")
    description: Mapped[str] = mapped_column(Text, nullable=False, comment="详细描述")
    level: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="等级：critical/major/minor/slight"
    )
    category: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="类型：human/object/environment/management"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
        comment="状态：pending/processing/reviewing/closed/rejected",
    )
    location: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True, comment="位置描述"
    )
    images: Mapped[Optional[list]] = mapped_column(
        JSON, nullable=True, comment="图片 URL 列表，格式：['/uploads/xxx.jpg']"
    )
    # G8：乐观锁版本号。每次 UPDATE 由 SQLAlchemy 自动 +1，
    # 并发修改时旧版本提交将抛出 StaleDataError → 服务层转 409，提示刷新重试。
    version: Mapped[int] = mapped_column(
        default=1, nullable=False, comment="乐观锁版本号（并发控制）"
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), comment="创建时间")
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    __mapper_args__ = {"version_id_col": version}

    # 关系
    assignments = relationship(
        "HazardAssignment", back_populates="hazard", cascade="all, delete-orphan"
    )
    rectifications = relationship(
        "HazardRectification", back_populates="hazard", cascade="all, delete-orphan"
    )
    reviews = relationship(
        "HazardReview", back_populates="hazard", cascade="all, delete-orphan"
    )
    reporter = relationship("User", back_populates="reported_hazards")

    __table_args__ = (
        Index("idx_hazards_status_level", "status", "level"),
        Index("idx_hazards_status_created", "status", "created_at"),  # F9：列表按状态过滤 + 时间倒序
    )


class HazardAssignment(Base):
    """隐患派单表：记录隐患指派给哪位责任人及截止日期。"""

    __tablename__ = "hazard_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    hazard_id: Mapped[int] = mapped_column(
        ForeignKey("hazards.id"), nullable=False, index=True, comment="隐患 ID"
    )
    assigner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True, comment="派单人 ID"
    )
    assignee_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True, comment="责任人 ID"
    )
    deadline: Mapped[datetime] = mapped_column(nullable=False, comment="整改截止日期")
    assigned_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="派单时间"
    )

    # 关系
    hazard = relationship("Hazard", back_populates="assignments")
    assigner = relationship(
        "User", back_populates="assignments_given",
        foreign_keys="HazardAssignment.assigner_id",
    )
    assignee = relationship(
        "User", back_populates="assigned_hazards",
        foreign_keys="HazardAssignment.assignee_id",
    )


class HazardRectification(Base):
    """隐患整改反馈表：记录整改措施及整改后图片。"""

    __tablename__ = "hazard_rectifications"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    hazard_id: Mapped[int] = mapped_column(
        ForeignKey("hazards.id"), nullable=False, index=True, comment="隐患 ID"
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True, comment="整改人 ID"
    )
    description: Mapped[str] = mapped_column(
        Text, nullable=False, comment="整改措施描述"
    )
    images: Mapped[Optional[list]] = mapped_column(
        JSON, nullable=True, comment="整改后图片 URL 列表"
    )
    submitted_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="提交时间"
    )

    # 关系
    hazard = relationship("Hazard", back_populates="rectifications")
    user = relationship("User", back_populates="rectifications")


class HazardReview(Base):
    """隐患验收表：记录验收结果（通过/驳回）及审核意见。"""

    __tablename__ = "hazard_reviews"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    hazard_id: Mapped[int] = mapped_column(
        ForeignKey("hazards.id"), nullable=False, index=True, comment="隐患 ID"
    )
    reviewer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, comment="审核人 ID"
    )
    result: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="验收结果：approved/rejected"
    )
    comment: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, comment="审核意见"
    )
    reviewed_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="审核时间"
    )

    # 关系
    hazard = relationship("Hazard", back_populates="reviews")
    reviewer = relationship("User", back_populates="reviews_given")
