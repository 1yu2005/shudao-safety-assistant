"""
LLM 调用日志模型（F10 AI 成本治理）。

记录每次 LLM 调用的场景、模型、token 用量与耗时，供管理员成本统计与调用审计。
- prompt_tokens/completion_tokens：优先取响应 usage（OpenAI 兼容接口），缺失时按字符估算
- cost：按配置单价（元/千 token）计算，仅在 token 真实命中时准确，估算值标记 estimated=1
- 表仅追加（insert-only），保留周期与聊天消息一致，由 cleanup_old_data.py 清理
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LlmCallLog(Base):
    """LLM 调用日志：单次 LLM 请求的成本与质量记录。"""

    __tablename__ = "llm_call_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, index=True, comment="发起用户 ID（后台任务可为空）"
    )
    scene: Mapped[str] = mapped_column(
        String(30), nullable=False, comment="调用场景：chat/ppt_outline/ppt_content/vlm"
    )
    model: Mapped[str] = mapped_column(
        String(50), nullable=False, comment="实际使用的模型名"
    )
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="ok", comment="结果：ok/error/timeout"
    )
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="输入 token 数")
    completion_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="输出 token 数"
    )
    cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, comment="本次调用成本（元）")
    estimated: Mapped[bool] = mapped_column(
        nullable=False, default=False, comment="token 是否估算（无 usage 时按字符数估算）"
    )
    duration_ms: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, comment="调用耗时（毫秒）"
    )
    prompt_hash: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, comment="prompt SHA-256（命中缓存分析）"
    )
    error: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, comment="错误摘要（不含堆栈，避免日志膨胀）"
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment="调用时间"
    )

    __table_args__ = (
        Index("idx_llm_logs_scene_time", "scene", "created_at"),  # 成本统计按场景+时间聚合
        Index("idx_llm_logs_user_time", "user_id", "created_at"),  # 单用户用量查询
    )
