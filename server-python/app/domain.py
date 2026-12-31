"""领域内核：结构化错误、纯业务规则、密码哈希与集中授权策略。"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import TRANSITIONS, Delegation, Permission, ReservationStatus, Resource, Role, User

MS_PER_HOUR = 3_600_000
CST = timezone(timedelta(hours=8))
_HASH_ALGORITHM = "pbkdf2_sha256"


@dataclass
class AppError(Exception):
    code: str
    message: str
    status: int = 400
    details: dict[str, Any] = field(default_factory=dict)


_ERROR_DEFAULTS = {
    "TIME_CONFLICT": (409, "该时段已被占用"), "VALIDATION_ERROR": (400, "请求参数不合法"),
    "FORBIDDEN": (403, "无权操作该资源"), "UNAUTHORIZED": (401, "请先登录"),
    "NOT_FOUND": (404, "资源不存在"), "INVALID_TRANSITION": (409, "非法状态流转"),
    "BLACKLISTED": (403, "账号已被限制预约"), "QUOTA_EXCEEDED": (409, "活跃预约数已达上限"),
    "IDEMPOTENCY_CONFLICT": (409, "幂等键已被不同请求使用"),
}


def err(code: str, message: str | None = None, **details: Any) -> AppError:
    status, default = _ERROR_DEFAULTS[code]
    return AppError(code, message or default, status, details)


def now_ms() -> int:
    return int(datetime.now(tz=timezone.utc).timestamp() * 1000)


def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    """半开区间 [start, end) 重叠判定；首尾相接不算重叠。"""
    return a_start < b_end and b_start < a_end


def assert_transition(current: ReservationStatus, target: ReservationStatus) -> None:
    if target not in TRANSITIONS[current]:
        raise err("INVALID_TRANSITION", f"不允许从 {current.value} 变更为 {target.value}")


def validate_booking_window(
    start_ms: int, end_ms: int, resource_open_hour: int, resource_close_hour: int, *,
    current_ms: int | None = None,
) -> None:
    """时长、提前量、开放时段、不跨天校验；任何写路径都必须先调用。"""
    s, current = get_settings(), now_ms() if current_ms is None else current_ms
    start_dt = datetime.fromtimestamp(start_ms / 1000, tz=CST)
    end_dt = datetime.fromtimestamp(end_ms / 1000, tz=CST)
    checks = [
        (end_ms <= start_ms, "结束时间必须晚于开始时间"),
        (end_ms - start_ms > s.max_duration_hours * MS_PER_HOUR,
         f"单次预约不能超过 {s.max_duration_hours} 小时"),
        (start_ms - current < s.min_lead_hours * MS_PER_HOUR,
         f"预约开始时间需至少提前 {s.min_lead_hours} 小时"),
        (start_ms - current > s.max_advance_days * 24 * MS_PER_HOUR,
         f"最多可预约未来 {s.max_advance_days} 天"),
        (start_dt.date() != end_dt.date(), "预约不可跨天"),
        (start_dt.hour * 60 + start_dt.minute < resource_open_hour * 60,
         f"资源每天 {resource_open_hour:02d}:00 才开放"),
        (end_dt.hour * 60 + end_dt.minute > resource_close_hour * 60,
         f"预约需在 {resource_close_hour:02d}:00 前结束"),
    ]
    for failed, message in checks:
        if failed:
            raise err("VALIDATION_ERROR", message)


def hash_password(password: str) -> str:
    iterations = get_settings().password_hash_iterations
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{_HASH_ALGORITHM}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations_text, salt_hex, digest_hex = encoded.split("$")
        if algorithm != _HASH_ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     bytes.fromhex(salt_hex), int(iterations_text))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def decode_token(token: str) -> dict[str, Any]:
    s = get_settings()
    try:
        return jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.PyJWTError:
        raise err("UNAUTHORIZED", "登录已过期，请重新登录") from None


_USER_PERMS = {
    Permission.RESOURCE_VIEW, Permission.RESERVATION_CREATE,
    Permission.RESERVATION_CANCEL, Permission.NOTIFICATION_VIEW,
}
_ADMIN_PERMS = _USER_PERMS | {Permission.APPROVAL_REVIEW, Permission.STATS_VIEW}


def has_permission(user: User, permission: Permission) -> bool:
    role = Role(user.role) if user.active else None
    return role is Role.SUPER_ADMIN or (role is not None and permission in (
        _ADMIN_PERMS if role is Role.ADMIN else _USER_PERMS))


def assert_permission(user: User, permission: Permission) -> None:
    if not has_permission(user, permission):
        raise err("FORBIDDEN", f"缺少权限：{permission.value}")


def can_manage_resource(db: Session, user: User, resource: Resource) -> bool:
    """超级管理员通吃；普通管理员需是资源负责人或被委托。"""
    if user.role == Role.SUPER_ADMIN.value:
        return True
    if user.role != Role.ADMIN.value:
        return False
    if resource.admin_id == user.id:
        return True
    return db.scalars(select(Delegation.id).where(
        Delegation.resource_id == resource.id, Delegation.admin_id == user.id)).first() is not None


def assert_can_manage(db: Session, user: User, resource: Resource) -> None:
    if not can_manage_resource(db, user, resource):
        raise err("FORBIDDEN", "只能审批自己负责或被委托的资源")
