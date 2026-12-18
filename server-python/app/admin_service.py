"""管理领域服务：用户管理、审批委托、违规记录、周期模板。

所有写路径收口于此，权限在入口用集中式 policy 判定。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .domain_rules import now_ms
from .enums import Permission, Role
from .errors import forbidden, not_found, validation
from .events import audit
from .models import Delegation, ReservationTemplate, Resource, User, Violation
from .permissions import assert_permission
from .schemas import DelegateOut, TemplateCreate, UserCreate, UserUpdate
from .security import hash_password

# ---------------- 用户管理 ----------------


def list_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id)).all())


def create_user(db: Session, admin: User, payload: UserCreate) -> User:
    assert_permission(admin, Permission.USER_MANAGE)
    if payload.role is Role.SUPER_ADMIN and admin.role != Role.SUPER_ADMIN.value:
        raise forbidden("仅超级管理员可创建超级管理员")
    exists = db.scalar(select(User.id).where(User.username == payload.username))
    if exists is not None:
        raise validation("用户名已存在")
    row = User(
        name=payload.name,
        username=payload.username,
        role=payload.role.value,
        password_hash=hash_password(payload.password),
        department=payload.department,
        active=True,
    )
    db.add(row)
    db.flush()
    audit(db, admin.id, "user.create", "user", row.id, username=row.username, role=row.role)
    return row


def update_user(db: Session, admin: User, user_id: int, payload: UserUpdate) -> User:
    assert_permission(admin, Permission.USER_MANAGE)
    row = db.get(User, user_id)
    if row is None:
        raise not_found("用户不存在")
    if payload.role is Role.SUPER_ADMIN and admin.role != Role.SUPER_ADMIN.value:
        raise forbidden("仅超级管理员可授予超级管理员")
    data = payload.model_dump(exclude_unset=True)
    if "role" in data and data["role"] is not None:
        data["role"] = data["role"].value
    for key, value in data.items():
        if value is not None:
            setattr(row, key, value)
    db.flush()
    audit(db, admin.id, "user.update", "user", row.id, **data)
    return row


# ---------------- 审批委托 ----------------


def list_delegations(db: Session, resource_id: int) -> list[DelegateOut]:
    rows = db.execute(
        select(Delegation, User.name)
        .join(User, User.id == Delegation.admin_id)
        .where(Delegation.resource_id == resource_id)
    ).all()
    return [
        DelegateOut(
            resource_id=d.resource_id,
            admin_id=d.admin_id,
            admin_name=name,
            created_at_ms=d.created_at_ms,
        )
        for d, name in rows
    ]


def add_delegation(db: Session, admin: User, resource_id: int, target_admin_id: int) -> DelegateOut:
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise not_found("资源不存在")
    # 只有资源负责人或超管能委托
    if admin.role != Role.SUPER_ADMIN.value and resource.admin_id != admin.id:
        raise forbidden("只有资源负责人可委托审批权")
    target = db.get(User, target_admin_id)
    if target is None or target.role != Role.ADMIN.value:
        raise validation("被委托人必须是管理员")
    exists = db.scalar(
        select(Delegation.id).where(
            Delegation.resource_id == resource_id, Delegation.admin_id == target_admin_id
        )
    )
    if exists is not None:
        raise validation("该管理员已被委托")
    row = Delegation(resource_id=resource_id, admin_id=target_admin_id, created_at_ms=now_ms())
    db.add(row)
    db.flush()
    audit(db, admin.id, "delegation.add", "resource", resource_id, admin_id=target_admin_id)
    return DelegateOut(
        resource_id=resource_id,
        admin_id=target_admin_id,
        admin_name=target.name,
        created_at_ms=row.created_at_ms,
    )


def remove_delegation(db: Session, admin: User, resource_id: int, target_admin_id: int) -> None:
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise not_found("资源不存在")
    if admin.role != Role.SUPER_ADMIN.value and resource.admin_id != admin.id:
        raise forbidden("只有资源负责人可撤销委托")
    row = db.scalar(
        select(Delegation).where(
            Delegation.resource_id == resource_id, Delegation.admin_id == target_admin_id
        )
    )
    if row is None:
        raise not_found("委托记录不存在")
    db.delete(row)
    db.flush()
    audit(db, admin.id, "delegation.remove", "resource", resource_id, admin_id=target_admin_id)


# ---------------- 违规记录 ----------------


def list_violations(db: Session, user_id: int | None = None) -> list[Violation]:
    stmt = select(Violation)
    if user_id is not None:
        stmt = stmt.where(Violation.user_id == user_id)
    return list(db.scalars(stmt.order_by(Violation.created_at_ms.desc())).all())


def record_violation(
    db: Session, admin: User, user_id: int, reason: str, reservation_id: int | None = None
) -> Violation:
    assert_permission(admin, Permission.USER_MANAGE)
    if db.get(User, user_id) is None:
        raise not_found("用户不存在")
    row = Violation(
        user_id=user_id,
        reservation_id=reservation_id,
        reason=reason,
        created_at_ms=now_ms(),
    )
    db.add(row)
    db.flush()
    audit(db, admin.id, "violation.add", "user", user_id, reason=reason)
    return row


# ---------------- 周期预约模板 ----------------


def list_templates(db: Session, user: User) -> list[ReservationTemplate]:
    return list(
        db.scalars(
            select(ReservationTemplate)
            .where(ReservationTemplate.applicant_id == user.id)
            .order_by(ReservationTemplate.id)
        ).all()
    )


def create_template(db: Session, user: User, payload: TemplateCreate) -> ReservationTemplate:
    if db.get(Resource, payload.resource_id) is None:
        raise not_found("资源不存在")
    # 分钟必须落在资源开放时段内
    resource = db.get(Resource, payload.resource_id)
    if resource is not None:
        out_of_range = (
            payload.start_minute < resource.open_hour * 60
            or payload.end_minute > resource.close_hour * 60
        )
        if out_of_range:
            raise validation("模板时段超出资源开放时间")
    row = ReservationTemplate(
        applicant_id=user.id,
        resource_id=payload.resource_id,
        weekday=payload.weekday,
        start_minute=payload.start_minute,
        end_minute=payload.end_minute,
        note=payload.note,
        enabled=True,
        created_at_ms=now_ms(),
    )
    db.add(row)
    db.flush()
    audit(db, user.id, "template.create", "template", row.id)
    return row


def delete_template(db: Session, user: User, template_id: int) -> None:
    row = db.get(ReservationTemplate, template_id)
    if row is None or row.applicant_id != user.id:
        raise not_found("模板不存在")
    db.delete(row)
    db.flush()
    audit(db, user.id, "template.delete", "template", template_id)
