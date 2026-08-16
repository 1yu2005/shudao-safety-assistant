"""审计日志统一写入服务（D4）。

各业务点在执行敏感操作（角色变更/启停/改密/注册审批等）时调用
record_audit() 追加一条审计记录；调用方负责 commit，与主业务同事务，
保证「操作必有痕迹」。
"""
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


async def record_audit(
    db: AsyncSession,
    *,
    user_id: int,
    action_type: str,
    target_type: str,
    target_id: Optional[int] = None,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> None:
    """写入一条审计日志。调用方负责 commit。

    注意：details 不得包含密码明文或哈希等敏感信息（密码修改只记状态）。
    """
    db.add(AuditLog(
        user_id=user_id,
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=ip_address,
        user_agent=user_agent,
    ))
