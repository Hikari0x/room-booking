"""业务服务层：预约写路径、候补转正、通知统计、用户与资源管理等全部业务规则。"""

import csv
import io
from collections import Counter
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import domain, schemas
from .config import get_settings
from .database import add_row, audit, count_rows, get_or_404, list_rows, notify
from .models import (
    OCCUPYING_STATUSES,
    Delegation,
    Notification,
    NotificationType,
    Permission,
    Reservation,
    ReservationStatus,
    ReservationTemplate,
    Resource,
    Role,
    User,
    Violation,
)

MS_PER_DAY = 24 * domain.MS_PER_HOUR
ACTIVE = list(OCCUPYING_STATUSES)
_BOOKABLE = [s.value for s in OCCUPYING_STATUSES] + [ReservationStatus.WAITLISTED.value]


def busy_slots(db: Session, resource_id: int, from_ms: int | None = None,
               to_ms: int | None = None) -> list[tuple[int, int]]:
    conds = [Reservation.resource_id == resource_id, Reservation.status.in_(ACTIVE)]
    conds += [Reservation.end_ms > from_ms] if from_ms is not None else []
    conds += [Reservation.start_ms < to_ms] if to_ms is not None else []
    return [(int(a), int(b)) for a, b in db.execute(
        select(Reservation.start_ms, Reservation.end_ms).where(*conds)).all()]


def _assert_eligible(db: Session, applicant: User) -> None:
    s = get_settings()
    violations = count_rows(db, Violation.user_id == applicant.id)
    if violations >= s.violation_blacklist_threshold:
        raise domain.err("BLACKLISTED", f"累计 {violations} 次违规，预约功能已被限制",
                  violation_count=violations, threshold=s.violation_blacklist_threshold)
    active = count_rows(db, Reservation.applicant_id == applicant.id,
                        Reservation.status.in_(_BOOKABLE))
    if active >= s.max_active_reservations:
        raise domain.err("QUOTA_EXCEEDED", f"最多同时保有 {s.max_active_reservations} 个活跃预约",
                  active_count=active)


def create_reservation(db: Session, applicant: User,
                       payload: schemas.ReservationCreate) -> Reservation:
    _assert_eligible(db, applicant)
    resource = get_or_404(db, Resource, payload.resource_id, "资源不存在")
    if not resource.enabled:
        raise domain.err("FORBIDDEN", "该资源已停用")
    start_ms, end_ms = payload.start_ms, payload.end_ms
    domain.validate_booking_window(start_ms, end_ms, resource.open_hour, resource.close_hour)
    conflict = any(domain.overlaps(start_ms, end_ms, a, b)
                   for a, b in busy_slots(db, resource.id, start_ms, end_ms))
    if conflict and not payload.allow_waitlist:
        raise domain.err("TIME_CONFLICT", "该时段已被占用，请选择其他时间或申请候补")
    status = ReservationStatus.WAITLISTED if conflict else ReservationStatus.PENDING
    row = add_row(db, Reservation, resource_id=resource.id, applicant_id=applicant.id,
                  start_ms=start_ms, end_ms=end_ms, status=status.value, note=payload.note,
                  reason="", created_at_ms=domain.now_ms())
    audit(db, applicant.id, "reservation.create", "reservation", row.id,
          resource_id=resource.id, status=status.value)
    return row


def decide_reservation(db: Session, admin: User, reservation_id: int,
                       target: ReservationStatus, reason: str = "") -> Reservation:
    if not domain.has_permission(admin, Permission.APPROVAL_REVIEW):
        raise domain.err("FORBIDDEN", "仅管理员可审批")
    if target not in (ReservationStatus.APPROVED, ReservationStatus.REJECTED):
        raise domain.err("VALIDATION_ERROR", "审批操作仅支持通过或驳回")
    row = get_or_404(db, Reservation, reservation_id, "预约不存在")
    resource = get_or_404(db, Resource, row.resource_id, "资源不存在")
    domain.assert_can_manage(db, admin, resource)
    domain.assert_transition(ReservationStatus(row.status), target)
    if target is ReservationStatus.REJECTED and not reason.strip():
        raise domain.err("VALIDATION_ERROR", "驳回必须填写原因")
    approved = target is ReservationStatus.APPROVED
    row.status, row.reason = target.value, ("" if approved else reason.strip())
    row.reviewed_by, row.reviewed_at_ms = admin.id, domain.now_ms()
    db.flush()
    nt = (NotificationType.RESERVATION_APPROVED if approved
          else NotificationType.RESERVATION_REJECTED)
    notify(db, row.applicant_id, nt.value, "预约审批结果",
           f"「{resource.name}」的预约已{'通过' if approved else '驳回'}", related_id=row.id)
    audit(db, admin.id, f"reservation.{target.value}", "reservation", row.id,
          applicant_id=row.applicant_id, reason=row.reason)
    if approved:
        promote_waitlist_for(db, resource.id, row.start_ms, row.end_ms, skip_id=row.id)
    return row


def cancel_reservation(db: Session, user: User, reservation_id: int) -> Reservation:
    row = get_or_404(db, Reservation, reservation_id, "预约不存在")
    if row.applicant_id != user.id and not domain.has_permission(user, Permission.APPROVAL_REVIEW):
        raise domain.err("FORBIDDEN", "只能取消自己的预约")
    domain.assert_transition(ReservationStatus(row.status), ReservationStatus.CANCELLED)
    was_active = row.status in [s.value for s in OCCUPYING_STATUSES]
    row.status = ReservationStatus.CANCELLED.value
    db.flush()
    audit(db, user.id, "reservation.cancel", "reservation", row.id)
    if was_active:
        promote_waitlist_for(db, row.resource_id, row.start_ms, row.end_ms, skip_id=row.id)
    return row


def promote_waitlist_for(db: Session, resource_id: int, freed_start: int,
                         freed_end: int, skip_id: int) -> list[Reservation]:
    """释放时段后按提交顺序 FIFO 转正重叠候补；转正后占用时段，后续候补保持等待。"""
    if not get_settings().auto_promote_waitlist:
        return []
    candidates = list_rows(db, Reservation, Reservation.created_at_ms.asc(),
                           resource_id=resource_id, status=ReservationStatus.WAITLISTED.value)
    promoted: list[Reservation] = []
    for row in candidates:
        if row.id == skip_id or not domain.overlaps(
            row.start_ms, row.end_ms, freed_start, freed_end
        ):
            continue
        if any(domain.overlaps(row.start_ms, row.end_ms, a, b)
               for a, b in busy_slots(db, resource_id, row.start_ms, row.end_ms)):
            continue
        domain.assert_transition(ReservationStatus(row.status), ReservationStatus.PENDING)
        row.status, row.reason = ReservationStatus.PENDING.value, ""
        db.flush()
        notify(db, row.applicant_id, NotificationType.WAITLIST_PROMOTED.value,
               "候补预约已转正", "您候补的时段已释放，预约已转为待审批，请及时关注。", row.id)
        promoted.append(row)
    return promoted


def list_resources(db: Session) -> list[Resource]:
    return list_rows(db, Resource, Resource.id, enabled=True)


def list_my_reservations(db: Session, user: User,
                         status: ReservationStatus | None = None) -> list[Reservation]:
    return list_rows(db, Reservation, Reservation.created_at_ms.desc(),
                 applicant_id=user.id, status=status.value if status else None)


def list_reviewed_by(db: Session, admin_id: int) -> list[Reservation]:
    return list_rows(db, Reservation, Reservation.reviewed_at_ms.desc(), reviewed_by=admin_id)


def list_approvals(db: Session, admin: User,
                   status: ReservationStatus | None = None) -> list[Reservation]:
    if not domain.has_permission(admin, Permission.APPROVAL_REVIEW):
        raise domain.err("FORBIDDEN", "仅管理员可查看审批列表")
    clauses = [Reservation.status == status.value] if status else []
    if admin.role != "super_admin":
        delegated = select(Delegation.resource_id).where(Delegation.admin_id == admin.id)
        managed = select(Resource.id).where(
            (Resource.admin_id == admin.id) | (Resource.id.in_(delegated)))
        clauses.append(Reservation.resource_id.in_(managed))
    return list(db.scalars(
        select(Reservation).where(*clauses).order_by(Reservation.created_at_ms.desc())))


def list_notifications(db: Session, user_id: int, unread_only: bool = False) -> list[Notification]:
    return list_rows(db, Notification, Notification.created_at_ms.desc(), limit=100,
                     user_id=user_id, is_read=False if unread_only else None)


def unread_count(db: Session, user_id: int) -> int:
    return count_rows(db, Notification.user_id == user_id, Notification.is_read.is_(False))


def mark_read(db: Session, user_id: int, notification_id: int) -> Notification:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user_id:
        raise domain.err("NOT_FOUND", "通知不存在")
    row.is_read = True
    db.flush()
    return row


def mark_all_read(db: Session, user_id: int) -> int:
    result = db.execute(update(Notification).where(
        Notification.user_id == user_id, Notification.is_read.is_(False)).values(is_read=True))
    db.flush()
    return int(getattr(result, "rowcount", 0) or 0)


def expire_pending(db: Session, actor_id: int) -> int:
    cutoff = domain.now_ms() - get_settings().pending_expire_hours * domain.MS_PER_HOUR
    expired = list(db.scalars(select(Reservation).where(
        Reservation.status == ReservationStatus.PENDING.value,
        Reservation.created_at_ms < cutoff)).all())
    for row in expired:
        resource = db.get(Resource, row.resource_id)
        row.status, row.reason = ReservationStatus.CANCELLED.value, "超时未审批，系统自动取消"
        db.flush()
        name = resource.name if resource else ""
        notify(db, row.applicant_id, NotificationType.RESERVATION_EXPIRED.value, "预约已超时取消",
               f"「{name}」的预约超时未审批，已自动取消。", related_id=row.id)
        audit(db, actor_id, "reservation.expire", "reservation", row.id)
    return len(expired)


def get_stats(db: Session, admin: User, window_days: int = 30) -> schemas.StatsOut:
    domain.assert_permission(admin, Permission.STATS_VIEW)
    window_days = window_days if 1 <= window_days <= 365 else 30
    since = domain.now_ms() - window_days * MS_PER_DAY
    rows = list(db.scalars(select(Reservation).where(Reservation.created_at_ms >= since)).all())
    counts = Counter(r.status for r in rows)
    summary = schemas.StatsSummary(total_reservations=len(rows),
        active_users=count_rows(db, User.active.is_(True)), window_days=window_days,
        **{s.value: counts.get(s.value, 0) for s in ReservationStatus})
    hours: dict[int, int] = {}
    for r in (x for x in rows if x.status == ReservationStatus.APPROVED.value):
        hours[r.resource_id] = hours.get(r.resource_id, 0) + r.end_ms - r.start_ms
    total_open = window_days * 14 * domain.MS_PER_HOUR
    occupancy = [schemas.OccupancyItem(
        resource_id=res.id, resource_name=res.name,
        approved_hours=round(hours.get(res.id, 0) / domain.MS_PER_HOUR, 2),
        total_open_hours=round(total_open / domain.MS_PER_HOUR, 2),
        occupancy_rate=round(hours.get(res.id, 0) / total_open * 100, 2) if total_open else 0.0)
        for res in list_rows(db, Resource, Resource.id, enabled=True)]
    return schemas.StatsOut(summary=summary, occupancy=occupancy)


def export_reservations_csv(db: Session, admin: User, window_days: int = 30) -> str:
    domain.assert_permission(admin, Permission.STATS_VIEW)
    stmt = (select(Reservation, Resource.name, User.name)
            .join(Resource, Resource.id == Reservation.resource_id)
            .join(User, User.id == Reservation.applicant_id)
            .where(Reservation.created_at_ms >= domain.now_ms() - window_days * MS_PER_DAY)
            .order_by(Reservation.created_at_ms.desc()))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "resource", "applicant", "start_ms", "end_ms",
                     "status", "note", "reason", "created_at_ms"])
    writer.writerows([r.id, rn, un, r.start_ms, r.end_ms, r.status,
                      r.note, r.reason, r.created_at_ms] for r, rn, un in db.execute(stmt).all())
    return buf.getvalue()


def create_user(db: Session, admin: User, payload: schemas.UserCreate) -> User:
    domain.assert_permission(admin, Permission.USER_MANAGE)
    if payload.role is Role.SUPER_ADMIN and admin.role != Role.SUPER_ADMIN.value:
        raise domain.err("FORBIDDEN", "仅超级管理员可创建超级管理员")
    if db.scalar(select(User.id).where(User.username == payload.username)) is not None:
        raise domain.err("VALIDATION_ERROR", "用户名已存在")
    row = add_row(db, User, name=payload.name, username=payload.username,
                  role=payload.role.value, password_hash=domain.hash_password(payload.password),
                  department=payload.department, active=True)
    audit(db, admin.id, "user.create", "user", row.id, username=row.username, role=row.role)
    return row


def update_user(db: Session, admin: User, user_id: int, payload: schemas.UserUpdate) -> User:
    domain.assert_permission(admin, Permission.USER_MANAGE)
    row = get_or_404(db, User, user_id, "用户不存在")
    data = payload.model_dump(exclude_unset=True)
    if data.get("role") is Role.SUPER_ADMIN and admin.role != Role.SUPER_ADMIN.value:
        raise domain.err("FORBIDDEN", "仅超级管理员可授予超级管理员")
    for key, value in data.items():
        if value is not None:
            setattr(row, key, value.value if isinstance(value, Role) else value)
    db.flush()
    audit(db, admin.id, "user.update", "user", row.id, **data)
    return row


def _delegation_owner(db: Session, admin: User, resource_id: int) -> Resource:
    resource = get_or_404(db, Resource, resource_id, "资源不存在")
    if admin.role != Role.SUPER_ADMIN.value and resource.admin_id != admin.id:
        raise domain.err("FORBIDDEN", "只有资源负责人可委托审批权")
    return resource


def _find_delegation(db: Session, resource_id: int, admin_id: int) -> Any:
    return db.scalar(select(Delegation).where(
        Delegation.resource_id == resource_id, Delegation.admin_id == admin_id))


def list_delegations(db: Session, resource_id: int) -> list[schemas.DelegateOut]:
    stmt = (select(Delegation, User.name).join(User, User.id == Delegation.admin_id)
            .where(Delegation.resource_id == resource_id))
    return [schemas.DelegateOut(resource_id=d.resource_id, admin_id=d.admin_id,
                        admin_name=name, created_at_ms=d.created_at_ms)
            for d, name in db.execute(stmt).all()]


def add_delegation(db: Session, admin: User, resource_id: int,
                   target_admin_id: int) -> schemas.DelegateOut:
    _delegation_owner(db, admin, resource_id)
    target = db.get(User, target_admin_id)
    if target is None or target.role != Role.ADMIN.value:
        raise domain.err("VALIDATION_ERROR", "被委托人必须是管理员")
    if _find_delegation(db, resource_id, target_admin_id) is not None:
        raise domain.err("VALIDATION_ERROR", "该管理员已被委托")
    row = add_row(db, Delegation, resource_id=resource_id, admin_id=target_admin_id,
                  created_at_ms=domain.now_ms())
    audit(db, admin.id, "delegation.add", "resource", resource_id, admin_id=target_admin_id)
    return schemas.DelegateOut(resource_id=resource_id, admin_id=target_admin_id,
                       admin_name=target.name, created_at_ms=row.created_at_ms)


def remove_delegation(db: Session, admin: User, resource_id: int, target_admin_id: int) -> None:
    _delegation_owner(db, admin, resource_id)
    row = _find_delegation(db, resource_id, target_admin_id)
    if row is None:
        raise domain.err("NOT_FOUND", "委托记录不存在")
    db.delete(row)
    db.flush()
    audit(db, admin.id, "delegation.remove", "resource", resource_id, admin_id=target_admin_id)


def list_violations(db: Session, user_id: int | None = None) -> list[Violation]:
    return list_rows(db, Violation, Violation.created_at_ms.desc(), user_id=user_id)


def record_violation(db: Session, admin: User, user_id: int, reason: str,
                     reservation_id: int | None = None) -> Violation:
    domain.assert_permission(admin, Permission.USER_MANAGE)
    get_or_404(db, User, user_id, "用户不存在")
    row = add_row(db, Violation, user_id=user_id, reservation_id=reservation_id,
                  reason=reason, created_at_ms=domain.now_ms())
    audit(db, admin.id, "violation.add", "user", user_id, reason=reason)
    return row


def list_templates(db: Session, user: User) -> list[ReservationTemplate]:
    return list_rows(db, ReservationTemplate, ReservationTemplate.id, applicant_id=user.id)


def create_template(db: Session, user: User,
                    payload: schemas.TemplateCreate) -> ReservationTemplate:
    resource = get_or_404(db, Resource, payload.resource_id, "资源不存在")
    if (payload.start_minute < resource.open_hour * 60
            or payload.end_minute > resource.close_hour * 60):
        raise domain.err("VALIDATION_ERROR", "模板时段超出资源开放时间")
    row = add_row(db, ReservationTemplate, applicant_id=user.id, resource_id=payload.resource_id,
                  weekday=payload.weekday, start_minute=payload.start_minute,
                  end_minute=payload.end_minute, note=payload.note, enabled=True,
                  created_at_ms=domain.now_ms())
    audit(db, user.id, "template.create", "template", row.id)
    return row


def delete_template(db: Session, user: User, template_id: int) -> None:
    row = db.get(ReservationTemplate, template_id)
    if row is None or row.applicant_id != user.id:
        raise domain.err("NOT_FOUND", "模板不存在")
    db.delete(row)
    db.flush()
    audit(db, user.id, "template.delete", "template", template_id)
