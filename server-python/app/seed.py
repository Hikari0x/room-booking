"""演示数据初始化：所有时间相对当前时刻生成，保证任何日期运行都满足规则。

运行：python -m app.seed [--reset]
"""

import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import get_settings
from .database import SessionLocal, init_db
from .domain_rules import now_ms
from .enums import ReservationStatus, Role
from .models import Reservation, Resource, User
from .security import hash_password

CST = timezone(timedelta(hours=8))


def _day_start_ms(days_ahead: int, hour: int = 0, minute: int = 0) -> int:
    """北京时间第 days_ahead 天的 hour:minute 对应 UTC 毫秒。"""
    now = datetime.now(tz=CST)
    day = (now + timedelta(days=days_ahead)).date()
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=CST)
    return int(local.timestamp() * 1000)


def _clear(session: Session) -> None:
    """按外键依赖顺序清空，保证可重复 seed。"""
    for table in (
        "idempotency_keys",
        "notifications",
        "audit_logs",
        "violations",
        "delegations",
        "reservation_templates",
        "reservations",
        "resources",
        "users",
    ):
        session.execute(text(f"DELETE FROM {table}"))
    session.commit()


def seed(reset: bool = False) -> None:
    init_db()
    settings = get_settings()
    pw = hash_password(settings.demo_password)
    session = SessionLocal()
    try:
        if reset:
            _clear(session)

        if session.query(User).count() > 0:
            print("[seed] 数据已存在，跳过（使用 --reset 可重建）")
            return

        admin = User(
            name="王管理员",
            username="admin",
            role=Role.ADMIN.value,
            password_hash=pw,
            department="教务处",
            active=True,
        )
        super_admin = User(
            name="系统管理员",
            username="root",
            role=Role.SUPER_ADMIN.value,
            password_hash=pw,
            department="信息中心",
            active=True,
        )
        alice = User(
            name="李明同学",
            username="liming",
            role=Role.USER.value,
            password_hash=pw,
            department="物理学院",
            active=True,
        )
        bob = User(
            name="张华同学",
            username="zhanghua",
            role=Role.USER.value,
            password_hash=pw,
            department="数学学院",
            active=True,
        )
        session.add_all([admin, super_admin, alice, bob])
        session.flush()

        resource_specs = [
            ("致远教学楼 A101", "classroom", "致远楼 A 区 1 层", 60, "物理学院"),
            ("致远教学楼 A203", "classroom", "致远楼 A 区 2 层", 45, "物理学院"),
            ("格物实验楼 302", "lab", "格物楼 3 层", 30, "物理学院"),
            ("格物实验楼 405", "lab", "格物楼 4 层", 30, "化学学院"),
            ("图书馆研讨室 1", "meeting_room", "图书馆 2 层", 8, "图书馆"),
            ("图书馆研讨室 2", "meeting_room", "图书馆 2 层", 8, "图书馆"),
            ("行政楼第一会议室", "meeting_room", "行政楼 5 层", 20, "校办"),
            ("多媒体教室 B102", "classroom", "博雅楼 B 区 1 层", 80, "文学院"),
            ("移动投影设备 #01", "equipment", "设备室 101", 1, "设备中心"),
            ("高清摄像设备 #02", "equipment", "设备室 101", 1, "设备中心"),
        ]
        resources = [
            Resource(
                name=name,
                type=rtype,
                location=loc,
                capacity=cap,
                open_hour=8,
                close_hour=22,
                admin_id=admin.id,
                department=dept,
                enabled=True,
            )
            for name, rtype, loc, cap, dept in resource_specs
        ]
        session.add_all(resources)
        session.flush()

        reservations = [
            Reservation(
                resource_id=resources[0].id,
                applicant_id=alice.id,
                start_ms=_day_start_ms(1, 9),
                end_ms=_day_start_ms(1, 11),
                status=ReservationStatus.APPROVED.value,
                note="高等数学辅导",
                reason="",
                created_at_ms=now_ms() - 3_600_000,
                reviewed_by=admin.id,
                reviewed_at_ms=now_ms() - 2_400_000,
            ),
            Reservation(
                resource_id=resources[1].id,
                applicant_id=bob.id,
                start_ms=_day_start_ms(1, 14),
                end_ms=_day_start_ms(1, 16),
                status=ReservationStatus.PENDING.value,
                note="物理小组讨论",
                reason="",
                created_at_ms=now_ms() - 1_800_000,
            ),
            Reservation(
                resource_id=resources[2].id,
                applicant_id=alice.id,
                start_ms=_day_start_ms(2, 10),
                end_ms=_day_start_ms(2, 12),
                status=ReservationStatus.PENDING.value,
                note="光学实验",
                reason="",
                created_at_ms=now_ms() - 900_000,
            ),
            Reservation(
                resource_id=resources[4].id,
                applicant_id=bob.id,
                start_ms=_day_start_ms(1, 15),
                end_ms=_day_start_ms(1, 17),
                status=ReservationStatus.REJECTED.value,
                note="社团活动",
                reason="该时段已被校级会议预定",
                created_at_ms=now_ms() - 7_200_000,
                reviewed_by=admin.id,
                reviewed_at_ms=now_ms() - 6_000_000,
            ),
            Reservation(
                resource_id=resources[8].id,
                applicant_id=alice.id,
                start_ms=_day_start_ms(2, 8),
                end_ms=_day_start_ms(2, 10),
                status=ReservationStatus.CANCELLED.value,
                note="临时取消",
                reason="",
                created_at_ms=now_ms() - 10_800_000,
            ),
            # 候补示例：与 resources[0] 已通过预约重叠，处于候补队列
            Reservation(
                resource_id=resources[0].id,
                applicant_id=bob.id,
                start_ms=_day_start_ms(1, 9),
                end_ms=_day_start_ms(1, 10),
                status=ReservationStatus.WAITLISTED.value,
                note="候补试用",
                reason="",
                created_at_ms=now_ms() - 600_000,
            ),
        ]
        session.add_all(reservations)
        session.commit()
        print(f"[seed] 完成：{len(resource_specs)} 个资源，4 个用户，{len(reservations)} 条预约")
        print(f"[seed] 账号：admin / root / liming / zhanghua，密码统一为 {settings.demo_password}")
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="清空后重建")
    args = parser.parse_args()
    seed(reset=args.reset)
