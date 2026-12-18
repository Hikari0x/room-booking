"""并发双写验证：两个请求同时抢占同一时段，必须恰好一个成功。"""

from concurrent.futures import ThreadPoolExecutor, as_completed

from conftest import iso, tomorrow_ms

from app.database import SessionLocal, write_transaction
from app.enums import ReservationStatus
from app.errors import AppError
from app.models import Reservation, Resource, User
from app.schemas import ReservationCreate
from app.service import create_reservation


def _try_create(resource_id: int, start_ms: int, end_ms: int, applicant_id: int) -> str:
    db = SessionLocal()
    try:
        user = db.get(User, applicant_id)
        payload = ReservationCreate(
            resource_id=resource_id,
            start_at=iso(start_ms),
            end_at=iso(end_ms),
        )
        try:
            with write_transaction(db):
                create_reservation(db, user, payload)
            return "success"
        except AppError as exc:
            db.rollback()
            return exc.code
        except Exception as exc:  # 锁超时等
            db.rollback()
            return f"error:{type(exc).__name__}"
    finally:
        db.close()


def test_concurrent_overlapping_creates_serialize():
    db = SessionLocal()
    try:
        resource = db.query(Resource).filter_by(enabled=1).first()
        users = db.query(User).filter_by(role="user").all()
    finally:
        db.close()

    start = tomorrow_ms(19)
    end = tomorrow_ms(20)
    target = resource.id
    # 先清理该时段任何人可能存在的记录，保证测试可重复
    db = SessionLocal()
    db.query(Reservation).filter(
        Reservation.resource_id == target,
        Reservation.start_ms < end,
        Reservation.end_ms > start,
    ).delete(synchronize_session=False)
    db.commit()
    db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(_try_create, target, start, end, users[0].id),
            pool.submit(_try_create, target, start, end, users[1].id),
        ]
        results = [f.result() for f in as_completed(futures)]

    assert results.count("success") == 1, f"期望恰好一个成功，实际 {results}"
    assert "TIME_CONFLICT" in results, f"期望另一个被冲突拦截，实际 {results}"

    # 复核数据库最终状态：只剩一条活跃预约
    db = SessionLocal()
    try:
        active = (
            db.query(Reservation)
            .filter(
                Reservation.resource_id == target,
                Reservation.status.in_(
                    [ReservationStatus.PENDING.value, ReservationStatus.APPROVED.value]
                ),
                Reservation.start_ms < end,
                Reservation.end_ms > start,
            )
            .count()
        )
    finally:
        db.close()
    assert active == 1, f"数据库应只有 1 条重叠预约，实际 {active}"
