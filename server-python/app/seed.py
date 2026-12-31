"""演示数据初始化：所有时间相对当前时刻生成，运行 python -m app.seed [--reset]。"""

import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from .config import get_settings
from .database import SessionLocal, init_db
from .domain import hash_password, now_ms
from .models import Base, Reservation, ReservationStatus, Resource, Role, User

CST = timezone(timedelta(hours=8))
H = 3_600_000


def _day_start_ms(days_ahead: int, hour: int = 0, minute: int = 0) -> int:
    day = (datetime.now(tz=CST) + timedelta(days=days_ahead)).date()
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=CST).timestamp() * 1000)


def seed(reset: bool = False) -> None:
    init_db()
    settings = get_settings()
    pw = hash_password(settings.demo_password)
    with SessionLocal() as session:
        if reset:
            for table in reversed(Base.metadata.sorted_tables):
                session.execute(text(f"DELETE FROM {table.name}"))
            session.commit()
        if session.query(User).count() > 0:
            print("[seed] 数据已存在，跳过（使用 --reset 可重建）")
            return

        user_specs = [("王管理员", "admin", Role.ADMIN, "教务处"),
                      ("系统管理员", "root", Role.SUPER_ADMIN, "信息中心"),
                      ("李明同学", "liming", Role.USER, "物理学院"),
                      ("张华同学", "zhanghua", Role.USER, "数学学院")]
        users = [User(name=n, username=u, role=r.value, password_hash=pw, department=d, active=True)
                 for n, u, r, d in user_specs]
        session.add_all(users)
        session.flush()
        admin, _, alice, bob = users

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
            ("高清摄像设备 #02", "equipment", "设备室 101", 1, "设备中心")]
        resources = [Resource(name=n, type=t, location=loc, capacity=cap, open_hour=8,
                              close_hour=22, admin_id=admin.id, department=dept, enabled=True)
                     for n, t, loc, cap, dept in resource_specs]
        session.add_all(resources)
        session.flush()
        r, now = [x.id for x in resources], now_ms()
        S = ReservationStatus
        # (资源, 申请人, 起始天/时, 结束天/时, 状态, 备注, 原因, 创建偏移, 审批人, 审批偏移)
        specs = [
            (r[0], alice.id, (1, 9), (1, 11), S.APPROVED, "高等数学辅导", "", 3 * H,
             admin.id, 2_400_000),
            (r[1], bob.id, (1, 14), (1, 16), S.PENDING, "物理小组讨论", "", 1_800_000, None, None),
            (r[2], alice.id, (2, 10), (2, 12), S.PENDING, "光学实验", "", 900_000, None, None),
            (r[4], bob.id, (1, 15), (1, 17), S.REJECTED, "社团活动", "该时段已被校级会议预定",
             2 * H, admin.id, 6_000_000),
            (r[8], alice.id, (2, 8), (2, 10), S.CANCELLED, "临时取消", "", 3 * H, None, None),
            (r[0], bob.id, (1, 9), (1, 10), S.WAITLISTED, "候补试用", "", 600_000, None, None)]
        reservations = [Reservation(
            resource_id=rid, applicant_id=uid, start_ms=_day_start_ms(*start),
            end_ms=_day_start_ms(*end), status=status.value, note=note, reason=reason,
            created_at_ms=now - created, reviewed_by=reviewer,
            reviewed_at_ms=now - reviewed if reviewed is not None else None)
            for rid, uid, start, end, status, note, reason, created, reviewer, reviewed in specs]
        session.add_all(reservations)
        session.commit()
        print(f"[seed] 完成：{len(resources)} 资源 / {len(users)} 用户 / {len(reservations)} 预约")
        print(f"[seed] 账号：admin / root / liming / zhanghua，密码统一为 {settings.demo_password}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="清空后重建")
    seed(reset=parser.parse_args().reset)
