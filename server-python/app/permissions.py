"""集中式授权策略（L1）：所有"谁能对什么做什么"的判断只有这一个出口。

设计原则：调用方永远不会自己拼 `if role == ...`，而是询问 policy 函数。
这样新增角色/委托规则时只需改一处，越权路径从结构上无处可藏。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .enums import Permission, Role
from .errors import forbidden
from .models import Delegation, Resource, User


def is_admin(user: User) -> bool:
    return user.role in (Role.ADMIN.value, Role.SUPER_ADMIN.value)


def can_manage_resource(db: Session, user: User, resource: Resource) -> bool:
    """能否审批某资源：超级管理员通吃；普通管理员需是负责人或被委托。"""
    if user.role == Role.SUPER_ADMIN.value:
        return True
    if user.role != Role.ADMIN.value:
        return False
    if resource.admin_id == user.id:
        return True
    delegated = db.scalars(
        select(Delegation.id).where(
            Delegation.resource_id == resource.id,
            Delegation.admin_id == user.id,
        )
    ).first()
    return delegated is not None


def assert_can_manage(db: Session, user: User, resource: Resource) -> None:
    if not can_manage_resource(db, user, resource):
        raise forbidden("只能审批自己负责或被委托的资源")


def has_permission(user: User, permission: Permission) -> bool:
    """权限点判定。用户权限随角色放大，便于未来接入 RBAC 表。"""
    if not user.active:
        return False
    role = Role(user.role)
    if role is Role.SUPER_ADMIN:
        return True
    if role is Role.ADMIN:
        return permission in {
            Permission.RESOURCE_VIEW,
            Permission.RESERVATION_CREATE,
            Permission.RESERVATION_CANCEL,
            Permission.APPROVAL_REVIEW,
            Permission.STATS_VIEW,
            Permission.NOTIFICATION_VIEW,
        }
    return permission in {
        Permission.RESOURCE_VIEW,
        Permission.RESERVATION_CREATE,
        Permission.RESERVATION_CANCEL,
        Permission.NOTIFICATION_VIEW,
    }


def assert_permission(user: User, permission: Permission) -> None:
    if not has_permission(user, permission):
        raise forbidden(f"缺少权限：{permission.value}")
