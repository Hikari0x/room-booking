"""API 数据契约：请求校验与响应序列化。"""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import NotificationType, Reservation, ReservationStatus, ResourceType, Role


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class IdOut(OrmModel):
    id: int


def _parse_ms(value: str) -> int:
    """接受 ISO8601 字符串或数字毫秒，统一转成 int 毫秒。"""
    if isinstance(value, (int, float)):
        return int(value)
    dt = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    return int((dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp() * 1000)


class UserOut(IdOut):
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


class DelegateOut(OrmModel):
    resource_id: int
    admin_id: int
    admin_name: str = ""
    created_at_ms: int


class ResourceOut(IdOut):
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


class ReservationCreate(BaseModel):
    resource_id: int = Field(gt=0)
    start_at: str
    end_at: str
    note: str = Field(default="", max_length=200)
    allow_waitlist: bool = False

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


class ReservationOut(IdOut):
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

    @model_validator(mode="before")
    @classmethod
    def _names(cls, data: Any) -> Any:
        return ({**data.__dict__, "resource_name": data.resource.name,
                 "applicant_name": data.applicant.name} if isinstance(data, Reservation) else data)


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


class TemplateOut(IdOut):
    resource_id: int
    weekday: int
    start_minute: int
    end_minute: int
    note: str
    enabled: bool


class NotificationOut(IdOut):
    type: NotificationType
    title: str
    content: str
    related_id: int | None = None
    is_read: bool
    created_at_ms: int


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


class ViolationOut(IdOut):
    user_id: int
    reservation_id: int | None = None
    reason: str
    created_at_ms: int


class LoginIn(BaseModel):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
