"""统计与报表服务：占用率、状态汇总、CSV 导出。"""

import csv
import io
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .domain_rules import now_ms
from .enums import Permission, ReservationStatus
from .models import Reservation, Resource, User
from .permissions import assert_permission
from .schemas import OccupancyItem, StatsOut, StatsSummary

MS_PER_HOUR = 3_600_000
MS_PER_DAY = 24 * MS_PER_HOUR


def get_stats(db: Session, admin: User, window_days: int = 30) -> StatsOut:
    assert_permission(admin, Permission.STATS_VIEW)
    if window_days < 1 or window_days > 365:
        window_days = 30

    now = now_ms()
    since = now - window_days * MS_PER_DAY
    rows = list(db.scalars(select(Reservation).where(Reservation.created_at_ms >= since)).all())
    counts = Counter(r.status for r in rows)
    summary = StatsSummary(
        total_reservations=len(rows),
        pending=counts.get(ReservationStatus.PENDING.value, 0),
        approved=counts.get(ReservationStatus.APPROVED.value, 0),
        rejected=counts.get(ReservationStatus.REJECTED.value, 0),
        cancelled=counts.get(ReservationStatus.CANCELLED.value, 0),
        waitlisted=counts.get(ReservationStatus.WAITLISTED.value, 0),
        active_users=int(db.scalar(select(func.count()).where(User.active.is_(True))) or 0),
        window_days=window_days,
    )

    resources = list(db.scalars(select(Resource).where(Resource.enabled.is_(True))).all())
    approved_hours: dict[int, int] = {}
    for r in rows:
        if r.status == ReservationStatus.APPROVED.value:
            approved_hours[r.resource_id] = approved_hours.get(r.resource_id, 0) + (
                r.end_ms - r.start_ms
            )
    total_open_ms = window_days * 14 * MS_PER_HOUR  # 默认 08:00-22:00 = 14 小时
    occupancy = [
        OccupancyItem(
            resource_id=res.id,
            resource_name=res.name,
            approved_hours=round(approved_hours.get(res.id, 0) / MS_PER_HOUR, 2),
            total_open_hours=round(total_open_ms / MS_PER_HOUR, 2),
            occupancy_rate=round(approved_hours.get(res.id, 0) / total_open_ms * 100, 2)
            if total_open_ms
            else 0.0,
        )
        for res in resources
    ]
    return StatsOut(summary=summary, occupancy=occupancy)


def export_reservations_csv(db: Session, admin: User, window_days: int = 30) -> str:
    assert_permission(admin, Permission.STATS_VIEW)
    since = now_ms() - window_days * MS_PER_DAY
    rows = list(
        db.execute(
            select(Reservation, Resource.name, User.name)
            .join(Resource, Resource.id == Reservation.resource_id)
            .join(User, User.id == Reservation.applicant_id)
            .where(Reservation.created_at_ms >= since)
            .order_by(Reservation.created_at_ms.desc())
        ).all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "resource",
            "applicant",
            "start_ms",
            "end_ms",
            "status",
            "note",
            "reason",
            "created_at_ms",
        ]
    )
    for r, resource_name, applicant_name in rows:
        writer.writerow(
            [
                r.id,
                resource_name,
                applicant_name,
                r.start_ms,
                r.end_ms,
                r.status,
                r.note,
                r.reason,
                r.created_at_ms,
            ]
        )
    return buf.getvalue()
