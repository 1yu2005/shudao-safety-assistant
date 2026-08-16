"""知识库索引重建服务（E4 知识库管理 / H2 文档失效机制）。

build_index 为同步阻塞 I/O（pypdf 解析 + GPU 批量向量化），
统一经 run_in_executor 丢线程池执行，避免阻塞事件循环；
重建完成后同步刷新 retriever 的内存 BM25 索引，保证检索立即生效。
"""
import asyncio

from loguru import logger


def _sync_rebuild(rebuild: bool = False) -> int:
    """同步执行：重建向量库 + 刷新 BM25 内存索引，返回写入 chunk 数。"""
    from app.rag.knowledge_loader import build_index, load_documents
    from app.rag.retriever import retriever

    n = build_index(rebuild=rebuild)
    chunks = load_documents()
    retriever.chunks = chunks
    retriever._build_bm25()
    logger.info("知识库索引重建完成，chunk 数={}", n)
    return n


async def rebuild_index(rebuild: bool = False) -> int:
    """异步入口：将同步重建丢入默认线程池执行，不阻塞事件循环。"""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _sync_rebuild, rebuild)
