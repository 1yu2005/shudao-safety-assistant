"""知识库管理 Pydantic Schema（E4 / H2）。"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class KnowledgeDocumentOut(BaseModel):
    """知识库文档列表项响应 Schema。"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    doc_type: str
    status: str
    version: int
    chunk_count: Optional[int] = None
    uploaded_by: Optional[int] = None
    uploader_name: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class KnowledgeDocumentListResponse(BaseModel):
    """知识库文档分页列表响应 Schema。"""
    items: List[KnowledgeDocumentOut]
    total: int
    page: int
    page_size: int
