"""JWT 鉴权与依赖注入：越权检查在依赖层完成，接口函数无需自行判断。"""

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .enums import Role
from .errors import forbidden, unauthorized
from .models import User
from .security import verify_password


def issue_token(user: User) -> str:
    settings = get_settings()
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "exp": datetime.now(tz=timezone.utc) + timedelta(hours=settings.token_expire_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        raise unauthorized("登录已过期，请重新登录") from None


def current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise unauthorized()
    payload = decode_token(authorization.removeprefix("Bearer ").strip())
    user_id = payload.get("sub")
    user = db.get(User, int(user_id)) if user_id else None
    if user is None or not user.active:
        raise unauthorized("用户不存在或已停用")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role not in (Role.ADMIN.value, Role.SUPER_ADMIN.value):
        raise forbidden("仅管理员可执行此操作")
    return user


def authenticate(db: Session, username: str, password: str) -> User:
    user = db.scalars(select(User).where(User.username == username)).first()
    if user is None or not user.active or not verify_password(password, user.password_hash):
        raise unauthorized("用户名或密码错误")
    return user
