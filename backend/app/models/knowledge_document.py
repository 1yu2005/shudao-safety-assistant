"""知识库文档模型（E4 知识库管理 / H2 文档失效机制）。

记录上传到 knowledge_base/ 的 PDF 文档元数据与索引状态：
- status: pending（排队重建）/ indexed（已入索引）/ failed（重建失败）
- version: 同名文档重新上传时 +1，触发全量索引重建，旧内容随之失效
- 删除文档记录即删除源文件并重建索引，实现「撤销联动索引更新」
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class KnowledgeDocument(Base):
    """知识库文档：一条已上传 PDF 的登记记录。"""

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="文件名（含扩展名，唯一标识源文件）"
    )
    doc_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="regulation",
        comment="文档类型：law/regulation/case（按文件名关键词识别）",
    )
    file_path: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="源文件绝对路径"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending",
        comment="索引状态：pending=待重建/indexed=已入索引/failed=重建失败",
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, comment="版本号：同名重新上传 +1（H2）"
    )
    chunk_count: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, comment="该文档产出的 chunk 数（重建后回填）"
    )
    uploaded_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True, comment="上传人 ID"
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="上传时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    uploader = relationship("User")

    def __repr__(self) -> str:
        return f"<KnowledgeDocument(id={self.id}, filename={self.filename!r}, status={self.status!r})>"
