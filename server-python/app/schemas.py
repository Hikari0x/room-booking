"""API 数据契约：请求校验与响应序列化，所有时间对外用 ISO8601 字符串。"""

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import NotificationType, ReservationStatus, ResourceType, Role


def to_iso(ms: int) -> str:
    dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone()
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _parse_ms(value: str) -> int:
    """接受 ISO8601 字符串、数字毫秒，统一转成 int 毫秒。"""
    if isinstance(value, (int, float)):
        return int(value)
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


# ---------------- 用户与权限 ----------------


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    username: str
    role: Role
    department: str = ""
    active: bool = True


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    role: Role = Role.USER
    department: str = Field(default="", max_length=64)


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    role: Role | None = None
    department: str | None = Field(default=None, max_length=64)
    active: bool | None = None


class DelegateIn(BaseModel):
    admin_id: int = Field(gt=0)


class DelegateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    resource_id: int
    admin_id: int
    admin_name: str = ""
    created_at_ms: int


# ---------------- 资源 ----------------


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    type: ResourceType
    location: str
    capacity: int
    open_hour: int
    close_hour: int
    admin_id: int
    department: str = ""
    enabled: bool


class BusySlot(BaseModel):
    start_ms: int
    end_ms: int


class ResourceDetail(ResourceOut):
    busy_slots: list[BusySlot]


# ---------------- 预约 ----------------


class ReservationCreate(BaseModel):
    resource_id: int = Field(gt=0)
    start_at: str
    end_at: str
    note: str = Field(default="", max_length=200)
    # 冲突时是否转入候补队列（默认拒绝，保持原有语义）
    allow_waitlist: bool = False

    @field_validator("start_at", "end_at")
    @classmethod
    def _check_time(cls, v: str) -> str:
        _parse_ms(v)
        return v

    @model_validator(mode="after")
    def _check_order(self) -> "ReservationCreate":
        if _parse_ms(self.end_at) <= _parse_ms(self.start_at):
            raise ValueError("结束时间必须晚于开始时间")
        return self

    @property
    def start_ms(self) -> int:
        return _parse_ms(self.start_at)

    @property
    def end_ms(self) -> int:
        return _parse_ms(self.end_at)


class DecisionIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class ReservationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    resource_id: int
    resource_name: str = ""
    applicant_id: int
    applicant_name: str = ""
    start_ms: int
    end_ms: int
    status: ReservationStatus
    note: str
    reason: str
    created_at_ms: int
    reviewed_by: int | None = None
    reviewed_at_ms: int | None = None


class TemplateCreate(BaseModel):
    resource_id: int = Field(gt=0)
    weekday: int = Field(ge=1, le=7)
    start_minute: int = Field(ge=0, le=1439)
    end_minute: int = Field(ge=1, le=1440)
    note: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _check_order(self) -> "TemplateCreate":
        if self.end_minute <= self.start_minute:
            raise ValueError("结束分钟必须大于开始分钟")
        return self


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    resource_id: int
    weekday: int
    start_minute: int
    end_minute: int
    note: str
    enabled: bool


# ---------------- 通知与审计 ----------------


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: NotificationType
    title: str
    content: str
    related_id: int | None = None
    is_read: bool
    created_at_ms: int


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    actor_id: int
    action: str
    target_type: str
    target_id: int
    detail: str
    created_at_ms: int


# ---------------- 统计与报表 ----------------


class OccupancyItem(BaseModel):
    resource_id: int
    resource_name: str
    approved_hours: float
    total_open_hours: float
    occupancy_rate: float


class StatsSummary(BaseModel):
    total_reservations: int
    pending: int
    approved: int
    rejected: int
    cancelled: int
    waitlisted: int
    active_users: int
    window_days: int


class StatsOut(BaseModel):
    summary: StatsSummary
    occupancy: list[OccupancyItem]


class ViolationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    reservation_id: int | None = None
    reason: str
    created_at_ms: int


# ---------------- 认证 ----------------


class LoginIn(BaseModel):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
