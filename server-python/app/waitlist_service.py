"""候补队列服务：时段释放后按提交时间顺序自动转正候补预约。

只依赖 domain_rules 与 models，避免与 service.py 循环导入。
调用方必须处于 write_transaction 中。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .domain_rules import assert_transition, overlaps
from .enums import NotificationType, ReservationStatus
from .events import notify
from .models import Reservation


def promote_waitlist_for(
    db: Session, resource_id: int, freed_start: int, freed_end: int, skip_id: int
) -> list[Reservation]:
    """尝试把与该时段重叠的候补预约转为 pending。

    规则：只转正与释放区间重叠的候补；转正后占用该时段，
    后续候补因与新生 pending 重叠而保持候补。按 created_at_ms 升序保证 FIFO。
    """
    settings = get_settings()
    if not settings.auto_promote_waitlist:
        return []

    candidates = list(
        db.scalars(
            select(Reservation)
            .where(
                Reservation.resource_id == resource_id,
                Reservation.status == ReservationStatus.WAITLISTED.value,
                Reservation.id != skip_id,
                Reservation.start_ms < freed_end,
                Reservation.end_ms > freed_start,
            )
            .order_by(Reservation.created_at_ms.asc())
        ).all()
    )

    promoted: list[Reservation] = []
    for row in candidates:
        # 与当前所有活跃预约复查冲突（含刚转正的）
        from sqlalchemy import select as _select

        busy = db.execute(
            _select(Reservation.start_ms, Reservation.end_ms).where(
                Reservation.resource_id == resource_id,
                Reservation.status.in_(
                    [ReservationStatus.PENDING.value, ReservationStatus.APPROVED.value]
                ),
                Reservation.id != row.id,
                Reservation.end_ms > row.start_ms,
                Reservation.start_ms < row.end_ms,
            )
        ).all()
        if any(overlaps(row.start_ms, row.end_ms, s, e) for s, e in busy):
            continue  # 仍被占用，继续候补

        assert_transition(ReservationStatus(row.status), ReservationStatus.PENDING)
        row.status = ReservationStatus.PENDING.value
        row.reason = ""
        db.flush()
        notify(
            db,
            row.applicant_id,
            NotificationType.WAITLIST_PROMOTED,
            "候补预约已转正",
            "您候补的时段已释放，预约已转为待审批，请及时关注。",
            related_id=row.id,
        )
        promoted.append(row)
    return promoted
