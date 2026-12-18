"""领域枚举与状态机：让非法状态在类型层就无法表示。"""

from enum import Enum


class Role(str, Enum):
    USER = "user"
    ADMIN = "admin"
    SUPER_ADMIN = "super_admin"


class ResourceType(str, Enum):
    CLASSROOM = "classroom"
    LAB = "lab"
    MEETING_ROOM = "meeting_room"
    EQUIPMENT = "equipment"


class ReservationStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    WAITLISTED = "waitlisted"


class Permission(str, Enum):
    """细粒度权限点：授权判定统一走 permissions.py 的 policy 函数。"""

    RESOURCE_VIEW = "resource:view"
    RESERVATION_CREATE = "reservation:create"
    RESERVATION_CANCEL = "reservation:cancel"
    APPROVAL_REVIEW = "approval:review"
    USER_MANAGE = "user:manage"
    STATS_VIEW = "stats:view"
    AUDIT_VIEW = "audit:view"
    NOTIFICATION_VIEW = "notification:view"


class NotificationType(str, Enum):
    RESERVATION_APPROVED = "reservation_approved"
    RESERVATION_REJECTED = "reservation_rejected"
    WAITLIST_PROMOTED = "waitlist_promoted"
    RESERVATION_EXPIRED = "reservation_expired"
    SYSTEM = "system"


# 占用时段的状态：候补不占用资源，因此不在其中
OCCUPYING_STATUSES = frozenset({ReservationStatus.PENDING, ReservationStatus.APPROVED})
# 进行中状态：包含候补，用于"活跃预约数"配额统计
ACTIVE_STATUSES = frozenset(
    {ReservationStatus.PENDING, ReservationStatus.APPROVED, ReservationStatus.WAITLISTED}
)

# 状态机：键为当前状态，值为允许迁移到的目标状态集合
TRANSITIONS: dict[ReservationStatus, frozenset[ReservationStatus]] = {
    ReservationStatus.PENDING: frozenset(
        {
            ReservationStatus.APPROVED,
            ReservationStatus.REJECTED,
            ReservationStatus.CANCELLED,
        }
    ),
    ReservationStatus.APPROVED: frozenset({ReservationStatus.CANCELLED}),
    ReservationStatus.WAITLISTED: frozenset(
        {ReservationStatus.PENDING, ReservationStatus.CANCELLED}
    ),
    ReservationStatus.REJECTED: frozenset(),
    ReservationStatus.CANCELLED: frozenset(),
}
