"""PPT 模板数据模型（E5 PPT 模板管理）。

管理「上传模板」登记信息：文件落在 PPT_TEMPLATE_DIR/{template_id}.pptx。
内置模板（business_blue 等）由 template_mapping.json 驱动，is_builtin=1 表示
受保护、不可删除；上传模板仅提供母版文件，渲染时布局/配色仍走内置映射。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, ForeignKey, func, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PptTemplate(Base):
    """PPT 模板登记表：一条上传模板记录。"""

    __tablename__ = "ppt_templates"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    template_id: Mapped[str] = mapped_column(
        String(50), nullable=False, unique=True, index=True,
        comment="模板标识（文件名同名，生成时按此引用）",
    )
    name: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="模板显示名称"
    )
    description: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, comment="模板描述"
    )
    file_path: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="模板 .pptx 文件绝对路径"
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="是否为默认模板"
    )
    is_builtin: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="是否内置模板（内置不可删除）"
    )
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True, comment="上传人 ID"
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="上传时间"
    )

    uploader = relationship("User")

    def __repr__(self) -> str:
        return f"<PptTemplate(id={self.id}, template_id={self.template_id!r})>"
