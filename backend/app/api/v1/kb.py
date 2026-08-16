"""知识库管理 API（E4 知识库管理 / H2 文档失效机制）。

前缀 /api/v1/admin/kb，全部端点 require_role("admin") 保护。
- 上传 PDF：登记 knowledge_documents（同名版本 +1）→ 后台全量重建索引
- 删除文档：删除源文件 + 记录 → 后台全量重建索引（旧内容随之失效）
- 重建索引：手动触发全量重建（上传/删除后自动触发，无需手动）

索引重建为同步阻塞 I/O（pypdf + 向量化），统一丢线程池（kb_service），
并通过后台任务执行避免阻塞请求线程；重建期间文档 status=pending，
完成后置 indexed、失败置 failed（前端据此展示状态）。
"""
import asyncio
import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, UploadFile
from loguru import logger
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import async_session, get_db
from app.core.deps import require_role
from app.core.response import BizException, success_response
from app.models.knowledge_document import KnowledgeDocument
from app.models.user import User
from app.rag.knowledge_loader import classify_doc_type
from app.schemas.kb import KnowledgeDocumentListResponse, KnowledgeDocumentOut
from app.services.kb_service import rebuild_index

router = APIRouter()

# 知识库目录（与 knowledge_loader.KB_DIR 对齐：backend/knowledge_base）
KB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "knowledge_base")
_MAX_PDF_SIZE = 50 * 1024 * 1024  # 单文件 ≤ 50MB

# 持有后台任务引用，防止被 GC 回收导致重建中断
_bg_tasks: set[asyncio.Task] = set()


def _spawn_bg_task(coro):
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


async def _rebuild_and_sync():
    """后台重建：全量重建向量库 + 刷新 BM25，随后按结果更新文档状态。"""
    try:
        chunk_count = await rebuild_index(rebuild=True)
        async with async_session() as db:
            await db.execute(
                update(KnowledgeDocument).values(status="indexed", chunk_count=chunk_count)
            )
            await db.commit()
        logger.info("知识库重建完成：chunk_count={}", chunk_count)
    except Exception as e:
        logger.exception("知识库重建失败：{}", e)
        async with async_session() as db:
            await db.execute(
                update(KnowledgeDocument).values(status="failed")
            )
            await db.commit()


@router.get("/documents", summary="管理员：知识库文档列表（分页）")
async def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None, description="按索引状态筛选：pending/indexed/failed"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """知识库文档分页列表（时间倒序）。"""
    filters = []
    if status:
        filters.append(KnowledgeDocument.status == status)

    count_stmt = select(func.count(KnowledgeDocument.id)).where(*filters)
    total = (await db.execute(count_stmt)).scalar() or 0

    # selectinload 预加载 uploader 关系，避免异步上下文中懒加载触发 MissingGreenlet
    result = await db.execute(
        select(KnowledgeDocument)
        .options(selectinload(KnowledgeDocument.uploader))
        .where(*filters)
        .order_by(KnowledgeDocument.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    docs = result.scalars().all()

    items = []
    for doc in docs:
        item = KnowledgeDocumentOut.model_validate(doc)
        item.uploader_name = doc.uploader.real_name if doc.uploader else None
        items.append(item)

    return success_response(
        data=KnowledgeDocumentListResponse(
            items=items, total=total, page=page, page_size=page_size
        ).model_dump()
    )


@router.post("/documents", summary="管理员：上传知识库文档（PDF）")
async def upload_document(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    """上传 PDF 并入索引。同名文件视为新版本（version +1），触发全量重建。"""
    # 1. 校验类型与大小
    if file.content_type != "application/pdf" and not (file.filename or "").lower().endswith(".pdf"):
        raise BizException(code=2003, message="仅支持 PDF 文档")
    content = await file.read()
    if not content:
        raise BizException(code=2002, message="上传文件为空")
    if len(content) > _MAX_PDF_SIZE:
        raise BizException(code=2002, message="文件大小超过限制（最大 50MB）")
    if not content.startswith(b"%PDF"):
        raise BizException(code=2003, message="文件内容不是有效的 PDF")

    # 2. 保存源文件（文件名唯一，与 knowledge_loader 扫描规则一致）
    os.makedirs(KB_DIR, exist_ok=True)
    filename = Path(file.filename or "knowledge.pdf").name  # 防路径穿越
    file_path = os.path.join(KB_DIR, filename)
    with open(file_path, "wb") as f:
        f.write(content)

    # 3. 登记文档（同名重新上传 → 版本 +1，旧版本内容失效由重建索引实现）
    result = await db.execute(
        select(KnowledgeDocument).where(KnowledgeDocument.filename == filename)
    )
    doc = result.scalar_one_or_none()
    if doc is None:
        doc = KnowledgeDocument(
            filename=filename,
            doc_type=classify_doc_type(filename),
            file_path=file_path,
            status="pending",
            version=1,
            uploaded_by=admin.id,
        )
        db.add(doc)
    else:
        doc.version += 1
        doc.status = "pending"
        doc.uploaded_by = admin.id
        doc.doc_type = classify_doc_type(filename)
        doc.file_path = file_path
    await db.commit()
    await db.refresh(doc)

    # 4. 后台全量重建（完成前文档为 pending 状态）
    _spawn_bg_task(_rebuild_and_sync())

    return success_response(
        data=KnowledgeDocumentOut.model_validate(doc).model_dump(),
        message="上传成功，正在重建知识库索引",
    )


@router.delete("/documents/{doc_id}", summary="管理员：删除知识库文档")
async def delete_document(
    doc_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """删除源文件与登记记录，并触发全量重建索引（H2：撤销联动索引更新）。"""
    doc = (await db.execute(
        select(KnowledgeDocument).where(KnowledgeDocument.id == doc_id)
    )).scalar_one_or_none()
    if doc is None:
        raise BizException(code=2001, message="文档不存在", http_status=404)

    # 删除源文件（不存在则忽略）
    if os.path.exists(doc.file_path):
        os.remove(doc.file_path)

    await db.delete(doc)
    await db.commit()

    _spawn_bg_task(_rebuild_and_sync())
    return success_response(message="文档已删除，正在重建知识库索引")


@router.post("/rebuild", summary="管理员：全量重建知识库索引")
async def rebuild_all(
    _: User = Depends(require_role("admin")),
):
    """手动触发全量重建（上传/删除后会自动触发，一般无需手动）。"""
    async with async_session() as db:
        await db.execute(update(KnowledgeDocument).values(status="pending"))
        await db.commit()
    _spawn_bg_task(_rebuild_and_sync())
    return success_response(message="正在重建知识库索引")
