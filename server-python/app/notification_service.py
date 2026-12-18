"""通知服务：站内信的读取、已读标记，以及待审批超时自动处理。"""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .domain_rules import now_ms
from .enums import NotificationType, ReservationStatus
from .errors import not_found
from .events import audit, notify
from .models import Notification, Reservation, Resource


def list_notifications(db: Session, user_id: int, unread_only: bool = False) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    return list(db.scalars(stmt.order_by(Notification.created_at_ms.desc()).limit(100)).all())


def unread_count(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count()).where(
                Notification.user_id == user_id, Notification.is_read.is_(False)
            )
        )
        or 0
    )


def mark_read(db: Session, user_id: int, notification_id: int) -> Notification:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user_id:
        raise not_found("通知不存在")
    row.is_read = True
    db.flush()
    return row


def mark_all_read(db: Session, user_id: int) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.flush()
    return int(getattr(result, "rowcount", 0) or 0)


def expire_pending(db: Session, actor_id: int) -> int:
    """将超过阈值的 pending 预约自动取消，并通知申请人。返回处理数量。"""
    settings = get_settings()
    cutoff = now_ms() - settings.pending_expire_hours * 3_600_000
    expired = list(
        db.scalars(
            select(Reservation).where(
                Reservation.status == ReservationStatus.PENDING.value,
                Reservation.created_at_ms < cutoff,
            )
        ).all()
    )
    for row in expired:
        resource = db.get(Resource, row.resource_id)
        row.status = ReservationStatus.CANCELLED.value
        row.reason = "超时未审批，系统自动取消"
        db.flush()
        notify(
            db,
            row.applicant_id,
            NotificationType.RESERVATION_EXPIRED,
            "预约已超时取消",
            f"「{resource.name if resource else ''}」的预约超时未审批，已自动取消。",
            related_id=row.id,
        )
        audit(db, actor_id, "reservation.expire", "reservation", row.id)
    return len(expired)
