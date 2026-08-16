"""
蜀道安全助手 — FastAPI 应用入口。

使用工厂模式 create_app() 创建应用实例。
启动命令：uvicorn app.main:app --reload --port 8000
"""

import os
import sys

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.log_masking import mask_sensitive_fields
from app.core.response import BizException

# ---------- 日志配置 ----------
# H1：日志输出前统一脱敏（location/phone/email 等敏感字段），不出现明文
def _mask_log_record(record) -> None:
    record["message"] = mask_sensitive_fields(record["message"])


logger.remove()
logger.configure(patcher=_mask_log_record)
logger.add(
    sys.stdout,
    colorize=True,
    format=(
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
        "<level>{message}</level>"
    ),
)

# 确保 logs/ 目录存在后添加文件日志（基于 __file__ 定位，避免 cwd 不同导致日志写到别处）
LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
os.makedirs(LOG_DIR, exist_ok=True)
logger.add(
    os.path.join(LOG_DIR, "app.log"),
    rotation="00:00",
    retention="7 days",
    encoding="utf-8",
)


# ---------- 应用工厂 ----------
def create_app() -> FastAPI:
    app = FastAPI(
        title="蜀道安全助手 API",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS 中间件
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS.split(","),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ---------- 全局异常处理 ----------
    @app.exception_handler(BizException)
    async def biz_exception_handler(request: Request, exc: BizException):
        return JSONResponse(
            status_code=exc.http_status,
            content={"code": exc.code, "message": exc.message, "data": None},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=400,
            content={"code": 1001, "message": "参数校验错误", "data": exc.errors()},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        # 根据 HTTP 状态码映射业务码与提示语
        http_code_map = {
            404: 2001,  # 资源不存在
            405: 1001,  # 方法不允许 → 归入参数类错误
            422: 1001,  # Pydantic 校验失败 → 参数校验错误
        }
        message_map = {
            404: "资源不存在",
            405: "方法不允许",
        }
        biz_code = http_code_map.get(exc.status_code, 5000)
        # 404/405 使用友好中文提示，422 保留 Pydantic 校验详情
        message = message_map.get(exc.status_code, str(exc.detail))
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": biz_code, "message": message, "data": None},
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled exception")
        return JSONResponse(
            status_code=500,
            content={"code": 5000, "message": "服务器内部错误", "data": None},
        )

    # ---------- 健康检查 ----------
    @app.get("/api/v1/health")
    async def health_check():
        return {"status": "ok", "version": "0.1.0"}

    # ---------- 静态文件挂载（上传图片访问） ----------
    from fastapi.staticfiles import StaticFiles

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    os.makedirs(os.path.join(settings.UPLOAD_DIR, "recognition"), exist_ok=True)
    app.mount(
        "/uploads",
        StaticFiles(directory=settings.UPLOAD_DIR),
        name="uploads",
    )

    # ---------- 路由注册 ----------
    from app.api.v1 import auth, upload, hazards, users, recognition, ai_session, ai_chat, ppt, hazard_stats, admin
    app.include_router(auth.router, prefix="/api/v1/auth", tags=["认证"])
    app.include_router(upload.router, prefix="/api/v1/upload", tags=["文件上传"])
    # 统计路由必须先于 hazards 注册：hazards 含动态段 /{hazard_id}，后注册者匹配靠前，
    # 若反序则 /stats/overview 会被当作 hazard_id 解析失败（hazards.py H07 内部同理）
    app.include_router(hazard_stats.router, prefix="/api/v1/hazards", tags=["统计"])
    app.include_router(hazards.router, prefix="/api/v1/hazards", tags=["隐患管理"])
    app.include_router(users.router, prefix="/api/v1/users", tags=["用户"])
    app.include_router(admin.router, prefix="/api/v1/admin", tags=["管理员"])
    app.include_router(ai_session.router, prefix="/api/v1", tags=["AI 会话"])
    app.include_router(ai_chat.router, prefix="/api/v1", tags=["AI对话"])
    app.include_router(recognition.router, prefix="/api/v1/recognition", tags=["隐患识别"])
    app.include_router(ppt.router, prefix="/api/v1/ppt", tags=["PPT"])

    # ---------- 生命周期事件 ----------
    @app.on_event("startup")
    async def startup():
        from app.core.database import init_db
        from app.core.redis import init_redis

        await init_db()
        await init_redis()

        # 预热加载 Embedding / Reranker 全局单例，避免首个请求卡 5-10s
        from app.rag import get_embedding_model, get_reranker_model
        get_embedding_model()
        get_reranker_model()

        # 4.12 追加：启动时加载知识库 & 构建 BM25 索引
        # load_documents / _build_bm25 均为同步阻塞 I/O，
        # 不应放 asyncio.create_task（会阻塞事件循环），
        # 放在 startup 事件中同步执行，服务就绪前必须完成
        try:
            from app.rag.knowledge_loader import load_documents
            from app.rag.vector_store import vector_store
            from app.rag.retriever import retriever

            chunks = load_documents()
            retriever.chunks = chunks
            retriever._build_bm25()

            if vector_store.count() == 0:
                from app.rag.knowledge_loader import build_index
                build_index(rebuild=False)
            logger.info("RAG warmup complete: BM25 built, vector chunks={}", vector_store.count())
        except Exception as e:
            logger.error("RAG warmup failed: {}", e)

        logger.info("Application startup complete.")

    @app.on_event("shutdown")
    async def shutdown():
        from app.core.database import close_db
        from app.core.redis import close_redis

        await close_db()
        await close_redis()
        logger.info("Application shutdown complete.")

    return app


# ---------- 模块级 app 实例 ----------
app = create_app()
