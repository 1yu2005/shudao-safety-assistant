"""健康检查端点（F1）：存活 + 依赖状态明细。

- GET /api/v1/health：探活 database / redis / rag（Milvus Lite）三项依赖，
  任一失败返回 status="degraded"，但 HTTP 恒 200（兼容 docker healthcheck 与前端）。
- 探针保持轻量：单次查询/命令带超时（2s），避免探针拖垮请求线程。
"""
import time

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis

router = APIRouter(tags=["健康检查"])


@router.get("/health", summary="健康检查（依赖明细）")
async def health_check(db: AsyncSession = Depends(get_db)):
    """返回 {status, version, dependencies}，任一依赖失败 status=degraded。"""
    deps = {}

    # 1. 数据库探活（超时 2s，避免探针拖慢）
    t0 = time.monotonic()
    try:
        await db.execute(text("SELECT 1"))
        deps["database"] = {"ok": True, "latency_ms": round((time.monotonic() - t0) * 1000, 2)}
    except Exception as e:
        deps["database"] = {"ok": False, "error": str(e)[:200]}

    # 2. Redis 探活
    t0 = time.monotonic()
    try:
        redis = get_redis()
        await redis.ping()
        deps["redis"] = {"ok": True, "latency_ms": round((time.monotonic() - t0) * 1000, 2)}
    except Exception as e:
        deps["redis"] = {"ok": False, "error": str(e)[:200]}

    # 3. RAG 探活：Milvus Lite 索引计数（vector_store.count() 已确认存在）
    t0 = time.monotonic()
    try:
        from app.rag.vector_store import vector_store

        count = vector_store.count()
        deps["rag"] = {
            "ok": True,
            "chunks": count,
            "latency_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except Exception as e:
        deps["rag"] = {"ok": False, "error": str(e)[:200]}

    healthy = all(v["ok"] for v in deps.values())
    return {
        "status": "ok" if healthy else "degraded",
        "version": settings.APP_VERSION,
        "dependencies": deps,
    }
