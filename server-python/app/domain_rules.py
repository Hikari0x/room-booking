"""纯函数形式的业务不变量：无 IO、无副作用，便于属性测试与复用。

时间统一用 UTC 毫秒时间戳存储与传输；开放时段的小时判断按北京时间 (UTC+8)。
"""

from datetime import datetime, timedelta, timezone

from .config import get_settings
from .enums import TRANSITIONS, ReservationStatus
from .errors import invalid_transition, validation

MS_PER_HOUR = 3_600_000
CST = timezone(timedelta(hours=8))


def now_ms() -> int:
    return int(datetime.now(tz=timezone.utc).timestamp() * 1000)


def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    """半开区间 [start, end) 重叠判定；首尾相接不算重叠。"""
    return a_start < b_end and b_start < a_end


def assert_transition(current: ReservationStatus, target: ReservationStatus) -> None:
    if target not in TRANSITIONS[current]:
        raise invalid_transition(f"不允许从 {current.value} 变更为 {target.value}")


def validate_booking_window(
    start_ms: int,
    end_ms: int,
    resource_open_hour: int,
    resource_close_hour: int,
    *,
    current_ms: int | None = None,
) -> None:
    """时长、提前量、开放时间三条校验。任何写路径都必须先调用它。"""
    settings = get_settings()
    current = now_ms() if current_ms is None else current_ms

    if end_ms <= start_ms:
        raise validation("结束时间必须晚于开始时间")
    duration = end_ms - start_ms
    if duration > settings.max_duration_hours * MS_PER_HOUR:
        raise validation(f"单次预约不能超过 {settings.max_duration_hours} 小时")

    lead = start_ms - current
    if lead < settings.min_lead_hours * MS_PER_HOUR:
        raise validation(f"预约开始时间需至少提前 {settings.min_lead_hours} 小时")
    if lead > settings.max_advance_days * 24 * MS_PER_HOUR:
        raise validation(f"最多可预约未来 {settings.max_advance_days} 天")

    start_dt = datetime.fromtimestamp(start_ms / 1000, tz=CST)
    end_dt = datetime.fromtimestamp(end_ms / 1000, tz=CST)
    if start_dt.date() != end_dt.date():
        raise validation("预约不可跨天")
    start_minutes = start_dt.hour * 60 + start_dt.minute
    end_minutes = end_dt.hour * 60 + end_dt.minute
    if start_minutes < resource_open_hour * 60:
        raise validation(f"资源每天 {resource_open_hour:02d}:00 才开放")
    if end_minutes > resource_close_hour * 60:
        raise validation(f"预约需在 {resource_close_hour:02d}:00 前结束")
    if duration > timedelta(hours=settings.max_duration_hours).total_seconds() * 1000:
        raise validation("预约时长超限")
