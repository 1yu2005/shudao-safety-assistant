"""用户数据模型 — SQLAlchemy 2.0 Mapped[] 新式写法。"""

from datetime import datetime
from typing import Optional

from sqlalchemy import String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True, comment="登录用户名"
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="BCrypt 密码哈希"
    )
    real_name: Mapped[str] = mapped_column(
        String(50), nullable=False, comment="真实姓名"
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="employee",
        index=True,  # F9：按角色筛选（管理列表/权限统计）
        comment="角色：admin/safety_officer/employee",
    )
    department: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, comment="所属部门"
    )
    phone: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True, comment="联系电话"
    )
    email: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, comment="电子邮箱"
    )
    avatar_url: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True, comment="头像地址"
    )
    is_active: Mapped[bool] = mapped_column(
        default=True, nullable=False, comment="是否启用"
    )
    # D9：注册审批状态（pending=待审批/approved=已通过/rejected=已拒绝）
    # 种子用户与历史存量用户为 approved，新注册用户由 register 流程显式赋值
    approval_status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False, index=True,
        comment="审批状态：pending=待审批/approved=已通过/rejected=已拒绝",
    )
    # C1：最后登录时间（nullable 兼容历史数据）
    last_login: Mapped[Optional[datetime]] = mapped_column(
        nullable=True, comment="最后登录时间"
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    # 关系
    reported_hazards = relationship("Hazard", back_populates="reporter")
    assignments_given = relationship(
        "HazardAssignment", back_populates="assigner", foreign_keys="HazardAssignment.assigner_id"
    )
    assigned_hazards = relationship(
        "HazardAssignment", back_populates="assignee", foreign_keys="HazardAssignment.assignee_id"
    )
    rectifications = relationship("HazardRectification", back_populates="user")
    reviews_given = relationship("HazardReview", back_populates="reviewer")
    ppt_projects = relationship("PptProject", back_populates="user")
    notifications = relationship("Notification", back_populates="user")

    def __repr__(self) -> str:
        return f"<User(id={self.id}, username={self.username!r}, role={self.role})>"
