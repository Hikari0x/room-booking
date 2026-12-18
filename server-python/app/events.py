"""事件记录单一出口：通知与审计日志的写入集中在此，写路径只调用它。

L1 原则：业务 service 不直接 new Notification/AuditLog，避免遗漏审计或通知。
调用方必须处于事务中（由 write_transaction 保证原子性）。
"""

import json
from typing import Any

from sqlalchemy.orm import Session

from .domain_rules import now_ms
from .enums import NotificationType
from .models import AuditLog, Notification


def notify(
    db: Session,
    user_id: int,
    type_: NotificationType,
    title: str,
    content: str = "",
    related_id: int | None = None,
) -> Notification:
    row = Notification(
        user_id=user_id,
        type=type_.value,
        title=title,
        content=content,
        related_id=related_id,
        is_read=False,
        created_at_ms=now_ms(),
    )
    db.add(row)
    return row


def audit(
    db: Session,
    actor_id: int,
    action: str,
    target_type: str,
    target_id: int,
    **details: Any,
) -> AuditLog:
    row = AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=json.dumps(details, ensure_ascii=False, sort_keys=True),
        created_at_ms=now_ms(),
    )
    db.add(row)
    return row
