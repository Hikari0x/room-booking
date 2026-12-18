"""SQLAlchemy ORM 模型 —— 表结构的唯一真相源（single source of truth）。

所有表、约束、索引只在此处定义；database.py 通过 Base.metadata.create_all 建表，
禁止再用手写 DDL 字符串重复描述结构（那正是旧版技术债的来源）。
"""

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .enums import ReservationStatus, Role


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('user','admin','super_admin')", name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))
    department: Mapped[str] = mapped_column(String(64), default="", server_default="")
    active: Mapped[bool] = mapped_column(Integer, default=1, server_default="1")

    @property
    def role_enum(self) -> Role:
        return Role(self.role)


class Resource(Base):
    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint("capacity >= 0", name="ck_resources_capacity"),
        CheckConstraint("close_hour > open_hour", name="ck_resources_hours"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    type: Mapped[str] = mapped_column(String(32))
    location: Mapped[str] = mapped_column(String(128))
    capacity: Mapped[int] = mapped_column(Integer, default=0)
    open_hour: Mapped[int] = mapped_column(Integer, default=8)
    close_hour: Mapped[int] = mapped_column(Integer, default=22)
    admin_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    department: Mapped[str] = mapped_column(String(64), default="", server_default="")
    enabled: Mapped[bool] = mapped_column(Integer, default=1, server_default="1")


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','rejected','cancelled','waitlisted')",
            name="ck_reservations_status",
        ),
        Index("idx_res_source", "resource_id", "status", "start_ms", "end_ms"),
        Index("idx_res_applicant", "applicant_id", "status"),
        Index("idx_res_reviewed_by", "reviewed_by", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resource_id: Mapped[int] = mapped_column(Integer, ForeignKey("resources.id"))
    applicant_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at_ms: Mapped[int] = mapped_column(Integer)
    reviewed_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    @property
    def status_enum(self) -> ReservationStatus:
        return ReservationStatus(self.status)


class Delegation(Base):
    """审批委托：资源负责人把某资源的审批权临时委托给另一名管理员。"""

    __tablename__ = "delegations"
    __table_args__ = (UniqueConstraint("resource_id", "admin_id", name="uq_delegation"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resource_id: Mapped[int] = mapped_column(Integer, ForeignKey("resources.id"))
    admin_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    created_at_ms: Mapped[int] = mapped_column(Integer)


class Violation(Base):
    """违规记录：累计到阈值自动触发预约限制（软黑名单）。"""

    __tablename__ = "violations"
    __table_args__ = (Index("idx_violation_user", "user_id", "created_at_ms"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    reservation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text)
    created_at_ms: Mapped[int] = mapped_column(Integer)


class Notification(Base):
    """站内信：审批结果、候补转正、超时处理等事件通知。"""

    __tablename__ = "notifications"
    __table_args__ = (Index("idx_notif_user", "user_id", "is_read", "created_at_ms"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(48))
    title: Mapped[str] = mapped_column(String(128))
    content: Mapped[str] = mapped_column(Text, default="", server_default="")
    related_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_read: Mapped[bool] = mapped_column(Integer, default=0, server_default="0")
    created_at_ms: Mapped[int] = mapped_column(Integer)


class AuditLog(Base):
    """审计日志：记录所有写操作的 who/when/what，append-only。"""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("idx_audit_actor", "actor_id", "created_at_ms"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(48))
    target_id: Mapped[int] = mapped_column(Integer)
    detail: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at_ms: Mapped[int] = mapped_column(Integer)


class ReservationTemplate(Base):
    """周期预约模板：每周固定星期几 + 起止分钟。"""

    __tablename__ = "reservation_templates"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 1 AND 7", name="ck_template_weekday"),
        CheckConstraint("end_minute > start_minute", name="ck_template_minutes"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    applicant_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    resource_id: Mapped[int] = mapped_column(Integer, ForeignKey("resources.id"))
    weekday: Mapped[int] = mapped_column(Integer)
    start_minute: Mapped[int] = mapped_column(Integer)
    end_minute: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    enabled: Mapped[bool] = mapped_column(Integer, default=1, server_default="1")
    created_at_ms: Mapped[int] = mapped_column(Integer)


class IdempotencyKey(Base):
    """幂等键：缓存 POST 首次响应，重复请求直接回放，杜绝重复预约。"""

    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    endpoint: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[str] = mapped_column(Text)
    status_code: Mapped[int] = mapped_column(Integer)
    created_at_ms: Mapped[int] = mapped_column(Integer)
