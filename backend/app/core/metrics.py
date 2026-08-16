"""Prometheus 指标导出（F3）。

提供：
- HTTP 请求计数 / 耗时直方图（按 method + 归一化路径 + 状态码分桶，控制标签基数）
- 应用内置指标：在线用户数、LLM 调用计数/耗时
- /metrics 端点（挂载于独立路由，无鉴权/无限流——Prometheus 拉取场景）

约定：
- 路径归一化：数字段替换为 {id}，避免每个资源 ID 产生独立时序（标签爆炸）
- LLM 指标由 llm_service 在调用入口/出口维护（见 services/llm_service.py）
"""
from time import time

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.requests import Request
from starlette.responses import Response

# ---------- 独立 Registry（不污染默认全局，便于测试隔离） ----------
registry = CollectorRegistry()

# HTTP 请求指标
http_requests_total = Counter(
    "http_requests_total",
    "HTTP 请求总数（method/归一化路径/状态码）",
    ["method", "path", "status"],
    registry=registry,
)
http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP 请求耗时（秒）",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
    registry=registry,
)

# 应用业务指标
online_users_gauge = Gauge(
    "app_online_users",
    "活跃用户数（近 REFRESH_TOKEN 有效期内登录/刷新过的用户，由登录/刷新/登出维护）",
    registry=registry,
)
llm_calls_total = Counter(
    "llm_calls_total",
    "LLM 调用次数（scene/模型/结果）",
    ["scene", "model", "status"],
    registry=registry,
)
llm_duration_seconds = Histogram(
    "llm_duration_seconds",
    "LLM 调用耗时（秒）",
    ["scene"],
    buckets=(0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0),
    registry=registry,
)


# ---------- 路径归一化（控制标签基数，F3） ----------
def normalize_path(path: str) -> str:
    """将路径中的数字段归一化为 {id}。

    例：/api/v1/hazards/12 → /api/v1/hazards/{id}
    忽略：/metrics 不参与统计（拉取端点自身无意义）；静态资源段保持原样。
    """
    if not path or path == "/metrics":
        return path
    parts = []
    for seg in path.split("/"):
        if seg.isdigit():
            seg = "{id}"
        parts.append(seg)
    return "/".join(parts)


# ---------- HTTP 指标中间件 ----------
class MetricsMiddleware:
    """Starlette HTTP 中间件：统计请求计数与耗时。

    仅在 settings.METRICS_ENABLED 时挂载；/metrics 自身跳过统计。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        request = Request(scope)
        path = normalize_path(request.url.path)
        if path == "/metrics":
            return await self.app(scope, receive, send)

        start = time()
        status_holder = {"status": 500}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration = time() - start
            http_requests_total.labels(
                method=scope["method"], path=path, status=str(status_holder["status"])
            ).inc()
            http_request_duration_seconds.labels(
                method=scope["method"], path=path
            ).observe(duration)


# ---------- /metrics 端点 ----------
def metrics_response() -> Response:
    """返回 Prometheus 格式指标文本（Content-Type: text/plain; version=0.0.4）。"""
    return Response(
        generate_latest(registry),
        media_type=CONTENT_TYPE_LATEST,
    )
