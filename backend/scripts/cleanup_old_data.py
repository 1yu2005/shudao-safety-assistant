"""数据保留与清理脚本（H5 数据保留与删除策略）。

按配置的保留天数清理历史数据：
- audit_logs：           超过 RETENTION_AUDIT_LOGS_DAYS 天
- chat_messages：        超过 RETENTION_CHAT_MESSAGES_DAYS 天（会话保留最新消息，空会话一并删除）
- ppt_projects：         超过 RETENTION_PPT_FILES_DAYS 天（含磁盘 .pptx 文件联动删除）
- notifications：        超过 RETENTION_NOTIFICATIONS_DAYS 天
- llm_call_logs：        超过 RETENTION_LLM_LOGS_DAYS 天（F10 成本日志）
- password_reset_tokens：已使用或已过期的重置令牌（TTL 短，不留存量）

用法（在 backend/ 目录执行）：
    python -m scripts.cleanup_old_data            # 按 .env / 配置执行清理
    python -m scripts.cleanup_old_data --dry-run  # 仅打印统计，不实际删除

注意：删除不可恢复，建议先 --dry-run 查看影响范围，并在非业务高峰期执行。
"""
import asyncio
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


from app.core.config import settings  # noqa: E402
from app.core.database import async_session  # noqa: E402
from app.models.audit_log import AuditLog  # noqa: E402
from app.models.chat import ChatMessage, ChatSession  # noqa: E402
from app.models.llm_call_log import LlmCallLog  # noqa: E402
from app.models.notification import Notification  # noqa: E402
from app.models.password_reset_token import PasswordResetToken  # noqa: E402
from app.models.ppt import PptProject  # noqa: E402


async def _cleanup(now: datetime, dry_run: bool) -> dict:
    """按各表配置的保留天数分别计算截止时间并清理。

    注意：各业务表时间列均为 naive datetime（server_default=func.now() /
    default=datetime.utcnow），故 cutoff 统一用 naive UTC 计算，避免与 DB
    值做 aware/naive 比较时报错。
    """
    async with async_session() as db:
        from sqlalchemy import delete, func, or_, select

        stats: dict[str, int] = {}

        def cutoff_for(days: int) -> datetime:
            return now - timedelta(days=days)

        # 1. 审计日志（RETENTION_AUDIT_LOGS_DAYS）
        audit_cutoff = cutoff_for(settings.RETENTION_AUDIT_LOGS_DAYS)
        n = (await db.execute(
            select(func.count()).select_from(AuditLog).where(AuditLog.created_at < audit_cutoff)
        )).scalar()
        stats["audit_logs"] = n
        if not dry_run and n:
            await db.execute(delete(AuditLog).where(AuditLog.created_at < audit_cutoff))

        # 2. 消息通知（RETENTION_NOTIFICATIONS_DAYS）
        notify_cutoff = cutoff_for(settings.RETENTION_NOTIFICATIONS_DAYS)
        n = (await db.execute(
            select(func.count()).select_from(Notification).where(Notification.created_at < notify_cutoff)
        )).scalar()
        stats["notifications"] = n
        if not dry_run and n:
            await db.execute(delete(Notification).where(Notification.created_at < notify_cutoff))

        # 3. 对话消息（RETENTION_CHAT_MESSAGES_DAYS，先删消息再删空会话）
        msg_cutoff = cutoff_for(settings.RETENTION_CHAT_MESSAGES_DAYS)
        n = (await db.execute(
            select(func.count()).select_from(ChatMessage).where(ChatMessage.created_at < msg_cutoff)
        )).scalar()
        stats["chat_messages"] = n
        if not dry_run and n:
            await db.execute(delete(ChatMessage).where(ChatMessage.created_at < msg_cutoff))
        empty_sessions = (await db.execute(
            select(func.count()).select_from(ChatSession).where(
                ~ChatSession.messages.any()
            )
        )).scalar()
        stats["empty_chat_sessions"] = empty_sessions
        if not dry_run and empty_sessions:
            await db.execute(delete(ChatSession).where(~ChatSession.messages.any()))

        # 4. PPT 项目（RETENTION_PPT_FILES_DAYS，联动删除磁盘文件）
        ppt_cutoff = cutoff_for(settings.RETENTION_PPT_FILES_DAYS)
        result = await db.execute(
            select(PptProject).where(PptProject.created_at < ppt_cutoff)
        )
        projects = result.scalars().all()
        stats["ppt_projects"] = len(projects)
        if not dry_run and projects:
            for project in projects:
                if project.file_path and os.path.exists(project.file_path):
                    os.remove(project.file_path)
                await db.delete(project)

        # 5. LLM 调用日志（RETENTION_LLM_LOGS_DAYS，F10）
        llm_cutoff = cutoff_for(settings.RETENTION_LLM_LOGS_DAYS)
        n = (await db.execute(
            select(func.count()).select_from(LlmCallLog).where(LlmCallLog.created_at < llm_cutoff)
        )).scalar()
        stats["llm_call_logs"] = n
        if not dry_run and n:
            await db.execute(delete(LlmCallLog).where(LlmCallLog.created_at < llm_cutoff))

        # 6. 密码重置令牌：已使用或已过期的一律清理（TTL 短，无长期价值）
        n = (await db.execute(
            select(func.count()).select_from(PasswordResetToken).where(
                or_(PasswordResetToken.used.is_(True), PasswordResetToken.expires_at < now)
            )
        )).scalar()
        stats["password_reset_tokens"] = n
        if not dry_run and n:
            await db.execute(delete(PasswordResetToken).where(
                or_(PasswordResetToken.used.is_(True), PasswordResetToken.expires_at < now)
            ))

        if not dry_run:
            await db.commit()
        return stats


async def main() -> None:
    dry_run = "--dry-run" in sys.argv
    # 与各业务表 naive datetime 口径一致，用 naive UTC
    now = datetime.utcnow()
    print(f"审计日志截止：{(now - timedelta(days=settings.RETENTION_AUDIT_LOGS_DAYS)):%Y-%m-%d}")
    print(f"通知截止：{(now - timedelta(days=settings.RETENTION_NOTIFICATIONS_DAYS)):%Y-%m-%d}")
    print(f"对话消息截止：{(now - timedelta(days=settings.RETENTION_CHAT_MESSAGES_DAYS)):%Y-%m-%d}")
    print(f"PPT 项目截止：{(now - timedelta(days=settings.RETENTION_PPT_FILES_DAYS)):%Y-%m-%d}")
    print(f"LLM 调用日志截止：{(now - timedelta(days=settings.RETENTION_LLM_LOGS_DAYS)):%Y-%m-%d}")
    print("===", "DRY-RUN（不实际删除）" if dry_run else "执行清理")

    stats = await _cleanup(now, dry_run)
    for key, value in stats.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    asyncio.run(main())
