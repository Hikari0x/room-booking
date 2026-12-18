"""预约领域服务：所有预约写路径的唯一入口。

鉴权 + 规则校验 + 冲突分流（拒绝/候补）+ 违规拦截 + 配额 + 通知审计均在此收口，
接口层无法绕过。所有写操作必须处于 write_transaction 中。
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .domain_rules import assert_transition, now_ms, overlaps, validate_booking_window
from .enums import OCCUPYING_STATUSES, NotificationType, Permission, ReservationStatus
from .errors import blacklisted, conflict, forbidden, not_found, quota_exceeded, validation
from .events import audit, notify
from .models import Delegation, Reservation, Resource, User, Violation
from .permissions import assert_can_manage, has_permission
from .schemas import ReservationCreate
from .waitlist_service import promote_waitlist_for

ACTIVE = list(OCCUPYING_STATUSES)
_BOOKABLE = [
    ReservationStatus.PENDING.value,
    ReservationStatus.APPROVED.value,
    ReservationStatus.WAITLISTED.value,
]


def _get_reservation(db: Session, reservation_id: int) -> Reservation:
    row = db.get(Reservation, reservation_id)
    if row is None:
        raise not_found("预约不存在")
    return row


def get_resource(db: Session, resource_id: int) -> Resource:
    row = db.get(Resource, resource_id)
    if row is None:
        raise not_found("资源不存在")
    return row


def busy_slots(
    db: Session, resource_id: int, from_ms: int | None = None, to_ms: int | None = None
) -> list[tuple[int, int]]:
    stmt = select(Reservation.start_ms, Reservation.end_ms).where(
        Reservation.resource_id == resource_id,
        Reservation.status.in_(ACTIVE),
    )
    if from_ms is not None:
        stmt = stmt.where(Reservation.end_ms > from_ms)
    if to_ms is not None:
        stmt = stmt.where(Reservation.start_ms < to_ms)
    return [(int(r[0]), int(r[1])) for r in db.execute(stmt).all()]


def _assert_not_blacklisted(db: Session, user: User) -> None:
    settings = get_settings()
    count = int(db.scalar(select(func.count()).where(Violation.user_id == user.id)) or 0)
    if count >= settings.violation_blacklist_threshold:
        raise blacklisted(
            f"累计 {count} 次违规，预约功能已被限制",
            violation_count=count,
            threshold=settings.violation_blacklist_threshold,
        )


def _assert_quota(db: Session, user: User) -> None:
    settings = get_settings()
    count = int(
        db.scalar(
            select(func.count()).where(
                Reservation.applicant_id == user.id,
                Reservation.status.in_(_BOOKABLE),
            )
        )
        or 0
    )
    if count >= settings.max_active_reservations:
        raise quota_exceeded(
            f"最多同时保有 {settings.max_active_reservations} 个活跃预约",
            active_count=count,
        )


def create_reservation(db: Session, applicant: User, payload: ReservationCreate) -> Reservation:
    """创建预约：黑/配额校验 + 窗口 + 冲突分流（拒绝或候补），全部在事务内。"""
    _assert_not_blacklisted(db, applicant)
    _assert_quota(db, applicant)

    resource = get_resource(db, payload.resource_id)
    if not resource.enabled:
        raise forbidden("该资源已停用")
    start_ms, end_ms = payload.start_ms, payload.end_ms
    validate_booking_window(start_ms, end_ms, resource.open_hour, resource.close_hour)

    has_conflict = any(
        overlaps(start_ms, end_ms, s, e) for s, e in busy_slots(db, resource.id, start_ms, end_ms)
    )
    if has_conflict and not payload.allow_waitlist:
        raise conflict("该时段已被占用，请选择其他时间或申请候补")

    status = ReservationStatus.WAITLISTED if has_conflict else ReservationStatus.PENDING
    row = Reservation(
        resource_id=resource.id,
        applicant_id=applicant.id,
        start_ms=start_ms,
        end_ms=end_ms,
        status=status.value,
        note=payload.note,
        reason="",
        created_at_ms=now_ms(),
    )
    db.add(row)
    db.flush()
    audit(
        db,
        applicant.id,
        "reservation.create",
        "reservation",
        row.id,
        resource_id=resource.id,
        status=status.value,
    )
    return row


def decide_reservation(
    db: Session,
    admin: User,
    reservation_id: int,
    target: ReservationStatus,
    reason: str = "",
) -> Reservation:
    """审批：集中式权限策略 + 状态机 + 通知 + 候补转正。"""
    if not has_permission(admin, Permission.APPROVAL_REVIEW):
        raise forbidden("仅管理员可审批")
    if target not in (ReservationStatus.APPROVED, ReservationStatus.REJECTED):
        raise validation("审批操作仅支持通过或驳回")

    row = _get_reservation(db, reservation_id)
    resource = get_resource(db, row.resource_id)
    assert_can_manage(db, admin, resource)
    assert_transition(ReservationStatus(row.status), target)
    if target is ReservationStatus.REJECTED and not reason.strip():
        raise validation("驳回必须填写原因")

    row.status = target.value
    row.reason = reason.strip() if target is ReservationStatus.REJECTED else ""
    row.reviewed_by = admin.id
    row.reviewed_at_ms = now_ms()
    db.flush()

    notify(
        db,
        row.applicant_id,
        NotificationType.RESERVATION_APPROVED
        if target is ReservationStatus.APPROVED
        else NotificationType.RESERVATION_REJECTED,
        "预约审批结果",
        f"「{resource.name}」的预约已{'通过' if target is ReservationStatus.APPROVED else '驳回'}",
        related_id=row.id,
    )
    audit(
        db,
        admin.id,
        f"reservation.{target.value}",
        "reservation",
        row.id,
        applicant_id=row.applicant_id,
        reason=row.reason,
    )

    if target is ReservationStatus.APPROVED:
        promote_waitlist_for(db, resource.id, row.start_ms, row.end_ms, skip_id=row.id)
    return row


def cancel_reservation(db: Session, user: User, reservation_id: int) -> Reservation:
    """取消预约：本人或管理员；释放时段后触发候补转正。"""
    row = _get_reservation(db, reservation_id)
    if row.applicant_id != user.id and not has_permission(user, Permission.APPROVAL_REVIEW):
        raise forbidden("只能取消自己的预约")
    assert_transition(ReservationStatus(row.status), ReservationStatus.CANCELLED)
    was_active = row.status in (
        ReservationStatus.PENDING.value,
        ReservationStatus.APPROVED.value,
    )
    row.status = ReservationStatus.CANCELLED.value
    db.flush()
    audit(db, user.id, "reservation.cancel", "reservation", row.id)
    if was_active:
        promote_waitlist_for(db, row.resource_id, row.start_ms, row.end_ms, skip_id=row.id)
    return row


def list_approvals(
    db: Session, admin: User, status: ReservationStatus | None = None
) -> list[Reservation]:
    if not has_permission(admin, Permission.APPROVAL_REVIEW):
        raise forbidden("仅管理员可查看审批列表")
    stmt = select(Reservation).join(Resource, Resource.id == Reservation.resource_id)
    if admin.role != "super_admin":
        managed_ids = [
            r[0]
            for r in db.execute(
                select(Resource.id).where(
                    (Resource.admin_id == admin.id)
                    | (
                        Resource.id.in_(
                            select(Delegation.resource_id).where(Delegation.admin_id == admin.id)
                        )
                    )
                )
            ).all()
        ]
        stmt = stmt.where(Resource.id.in_(managed_ids))
    if status is not None:
        stmt = stmt.where(Reservation.status == status.value)
    return list(db.scalars(stmt.order_by(Reservation.created_at_ms.desc())).all())


def list_resources(db: Session) -> list[Resource]:
    stmt = select(Resource).where(Resource.enabled.is_(True)).order_by(Resource.id)
    return list(db.scalars(stmt).all())


def list_my_reservations(
    db: Session, user: User, status: ReservationStatus | None = None
) -> list[Reservation]:
    stmt = select(Reservation).where(Reservation.applicant_id == user.id)
    if status is not None:
        stmt = stmt.where(Reservation.status == status.value)
    return list(db.scalars(stmt.order_by(Reservation.created_at_ms.desc())).all())


def list_reviewed_by(db: Session, admin_id: int) -> list[Reservation]:
    stmt = select(Reservation).where(Reservation.reviewed_by == admin_id)
    return list(db.scalars(stmt.order_by(Reservation.reviewed_at_ms.desc())).all())


def resource_stats(db: Session) -> list[tuple[int, int]]:
    """返回 (resource_id, 活跃预约数)。"""
    stmt = (
        select(Reservation.resource_id, func.count())
        .where(Reservation.status.in_(ACTIVE))
        .group_by(Reservation.resource_id)
    )
    return [(int(r[0]), int(r[1])) for r in db.execute(stmt).all()]
