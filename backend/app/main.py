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
from app.core.trace import get_trace_id_or_dash, new_trace_id, reset_trace_id, set_trace_id


# ---------- 日志配置（F2/F4） ----------
# H1：日志输出前统一脱敏（location/phone/email 等敏感字段），不出现明文
# F2：trace_id 注入每条日志（text 格式展示前缀，json 格式写入 extra）
def _mask_log_record(record) -> None:
    record["message"] = mask_sensitive_fields(record["message"])
    record["extra"]["trace_id"] = get_trace_id_or_dash()


logger.remove()
logger.configure(patcher=_mask_log_record)

# 控制台：text 彩色 / json 结构化（serialize=True 输出 JSON 行，可对接采集系统）
if settings.LOG_FORMAT == "json":
    logger.add(
        sys.stdout,
        serialize=True,
        format="{message}",
        level=settings.LOG_LEVEL,
    )
else:
    logger.add(
        sys.stdout,
        colorize=True,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{extra[trace_id]}</cyan> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        ),
        level=settings.LOG_LEVEL,
    )

# F4：文件日志保留周期可配置（LOG_RETENTION_DAYS）；0 表示不落盘（仅控制台）
LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
if settings.LOG_RETENTION_DAYS > 0:
    os.makedirs(LOG_DIR, exist_ok=True)
    logger.add(
        os.path.join(LOG_DIR, "app.log"),
        rotation=settings.LOG_ROTATION_TIME,
        retention=f"{settings.LOG_RETENTION_DAYS} days",
        encoding="utf-8",
        serialize=(settings.LOG_FORMAT == "json"),
    )


# ---------- 应用工厂 ----------
def create_app() -> FastAPI:
    app = FastAPI(
        title="蜀道安全助手 API",
        version=settings.APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS 中间件（D7 生产限制）：
    # - 来源白名单从 settings.CORS_ORIGINS 读取（逗号分隔），不硬编码 "*"
    # - 后端使用 Bearer Token 鉴权（非 Cookie），allow_credentials 恒为 False，
    #   避免 "*" + credentials 的非法组合，也无需处理预检携带凭据
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS.split(","),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition"],
    )

    # F2：trace_id 中间件——每个请求生成唯一追踪号，透出响应头并注入日志上下文
    @app.middleware("http")
    async def add_trace_id(request: Request, call_next):
        trace_id = new_trace_id()
        set_trace_id(trace_id)
        try:
            response = await call_next(request)
            response.headers["X-Trace-Id"] = trace_id
            return response
        finally:
            reset_trace_id()

    # F3：Prometheus HTTP 指标中间件（受 METRICS_ENABLED 控制）
    if settings.METRICS_ENABLED:
        from app.core.metrics import MetricsMiddleware

        app.add_middleware(MetricsMiddleware)

    # H4：安全响应头（CSP/点击劫持/MIME 嗅探/Referrer 策略）。
    # /docs /redoc 为 Swagger 静态页面（依赖 CDN 脚本），排除在 CSP 之外以免破坏。
    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path not in ("/docs", "/redoc", "/openapi.json"):
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "img-src 'self' data:; "
                "style-src 'self' 'unsafe-inline'; "
                "script-src 'self'"
            )
        return response

    # ---------- 全局异常处理 ----------
    @app.exception_handler(BizException)
    async def biz_exception_handler(request: Request, exc: BizException):
        return JSONResponse(
            status_code=exc.http_status,
            content={"code": exc.code, "message": exc.message, "data": None},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        # 只回传字段定位与错误类型/原因，剥离 input 值（避免泄露用户输入内容，D8）
        errors = [
            {"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=400,
            content={"code": 1001, "message": "参数校验错误，请检查输入项", "data": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        # 根据 HTTP 状态码映射业务码与可行动提示（D8）
        http_code_map = {
            404: 2001,  # 资源不存在
            405: 1001,  # 方法不允许 → 归入参数类错误
            422: 1001,  # Pydantic 校验失败 → 参数校验错误
        }
        message_map = {
            404: "您访问的内容不存在或已被删除，请刷新后重试",
            405: "请求方法不被支持，请检查操作方式",
        }
        biz_code = http_code_map.get(exc.status_code, 5000)
        # 404/405 使用可行动中文提示，422 保留 Pydantic 校验详情
        message = message_map.get(exc.status_code, str(exc.detail))
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": biz_code, "message": message, "data": None},
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled exception")
        # 500 不向用户暴露堆栈或内部细节（D8）
        return JSONResponse(
            status_code=500,
            content={"code": 5000, "message": "服务暂时不可用，请稍后重试或联系管理员", "data": None},
        )

    # ---------- 健康检查（F1，已迁移至独立路由） ----------
    # 由 app.include_router(health.router, prefix="/api/v1") 注册，
    # 探活明细见 api/v1/health.py

    # ---------- 启动打印生效配置（G1，敏感字段脱敏） ----------
    def _log_effective_config() -> None:
        """打印生效配置，密钥/密码等敏感字段脱敏，便于部署排障。

        脱敏规则：
        - 字段名含 SECRET/PASSWORD/API_KEY/TOKEN → 视为敏感；
        - DATABASE_URL / REDIS_URL 连接串内嵌凭据 → 单独脱敏；
        - 空值不打印 ***（避免误导排障）。
        """
        sensitive_keywords = ("SECRET", "PASSWORD", "API_KEY", "TOKEN")
        credential_urls = {"DATABASE_URL", "DATABASE_URL_SYNC", "REDIS_URL"}
        for key, value in settings.model_dump().items():
            if value and (
                any(k in key for k in sensitive_keywords) or key in credential_urls
            ):
                value = "***"
            logger.info("配置生效：{}={}", key, value)

    _log_effective_config()

    # ---------- 静态文件挂载（上传图片访问，D5 分目录） ----------
    from fastapi.staticfiles import StaticFiles

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    for sub in ("recognition", "hazards", "avatars"):
        os.makedirs(os.path.join(settings.UPLOAD_DIR, sub), exist_ok=True)
    app.mount(
        "/uploads",
        StaticFiles(directory=settings.UPLOAD_DIR),
        name="uploads",
    )

    # ---------- 路由注册 ----------
    from app.api.v1 import (
        admin,
        ai_chat,
        ai_session,
        ai_share,
        auth,
        hazard_stats,
        hazards,
        health,
        kb,
        notifications,
        ppt,
        recognition,
        upload,
        users,
    )
    app.include_router(health.router, prefix="/api/v1", tags=["健康检查"])
    # F3：Prometheus 指标端点（无需鉴权，供采集器拉取；拉取端点不参与限流/指标统计）
    if settings.METRICS_ENABLED:
        from fastapi import APIRouter

        from app.core.metrics import metrics_response

        metrics_router = APIRouter(tags=["监控指标"])

        @metrics_router.get("/metrics", include_in_schema=False)
        async def metrics_endpoint():
            return metrics_response()

        app.include_router(metrics_router)
    app.include_router(auth.router, prefix="/api/v1/auth", tags=["认证"])
    app.include_router(upload.router, prefix="/api/v1/upload", tags=["文件上传"])
    # 统计路由必须先于 hazards 注册：hazards 含动态段 /{hazard_id}，后注册者匹配靠前，
    # 若反序则 /stats/overview 会被当作 hazard_id 解析失败（hazards.py H07 内部同理）
    app.include_router(hazard_stats.router, prefix="/api/v1/hazards", tags=["统计"])
    app.include_router(hazards.router, prefix="/api/v1/hazards", tags=["隐患管理"])
    app.include_router(users.router, prefix="/api/v1/users", tags=["用户"])
    app.include_router(admin.router, prefix="/api/v1/admin", tags=["管理员"])
    app.include_router(notifications.router, prefix="/api/v1/notifications", tags=["消息通知"])
    app.include_router(kb.router, prefix="/api/v1/admin/kb", tags=["管理员-知识库"])
    app.include_router(ai_session.router, prefix="/api/v1", tags=["AI 会话"])
    app.include_router(ai_chat.router, prefix="/api/v1", tags=["AI对话"])
    app.include_router(ai_share.router, prefix="/api/v1", tags=["AI分享"])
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
            from app.rag.retriever import retriever
            from app.rag.vector_store import vector_store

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
