"""请求链路追踪（F2）。

为每个 HTTP 请求生成全局唯一 trace_id，注入日志便于串联排查：
- 响应头 X-Trace-Id 透出（前端/采集系统可见）
- 日志记录自动附带 trace_id（text 格式显示前缀，JSON 格式写入 extra 字段）

实现：contextvar 存储当前请求的 trace_id；中间件在请求入口设置、
请求结束清理（asyncio 协程内自动隔离，不跨请求串号）。
"""
import uuid
from contextvars import ContextVar

_trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")


def new_trace_id() -> str:
    """生成新的 trace_id（UUID hex 前 16 位）。"""
    return uuid.uuid4().hex[:16]


def set_trace_id(trace_id: str) -> None:
    """设置当前上下文 trace_id。"""
    _trace_id_var.set(trace_id)


def get_trace_id() -> str:
    """读取当前上下文 trace_id，未设置时返回空串。"""
    return _trace_id_var.get()


def get_trace_id_or_dash() -> str:
    """读取当前上下文 trace_id，未设置时返回 "-"（供日志格式化）。"""
    return get_trace_id() or "-"


def reset_trace_id() -> None:
    """清除当前上下文 trace_id（请求结束调用，避免任务复用串号）。"""
    _trace_id_var.set("")
