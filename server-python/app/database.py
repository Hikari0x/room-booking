"""SQLite 持久化、BEGIN IMMEDIATE 事务与通知/审计写入出口。"""

import json
from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated, Any, TypeVar

from fastapi import Depends
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings
from .domain import err, now_ms
from .models import AuditLog, Base, Notification

T = TypeVar("T", bound=Base)
settings = get_settings()
engine: Engine = create_engine(settings.database_url, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _enable_sqlite_features(dbapi_connection: Any, _: Any) -> None:
    # 关闭隐式 BEGIN，由 begin 事件发出 BEGIN IMMEDIATE，使写事务从开始就持写锁
    dbapi_connection.isolation_level = None
    cur = dbapi_connection.cursor()
    for sql in ("PRAGMA journal_mode=WAL", "PRAGMA foreign_keys=ON", "PRAGMA busy_timeout=5000"):
        cur.execute(sql)
    cur.close()


@event.listens_for(engine, "begin")
def _begin_immediate(conn: Any) -> None:
    conn.exec_driver_sql("BEGIN IMMEDIATE")


def init_db(engine_: Engine | None = None) -> None:
    Base.metadata.create_all(engine_ or engine)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db


@contextmanager
def write_transaction(db: Session) -> Generator[Session, None, None]:
    if not db.in_transaction():
        db.begin()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise


def get_write_db(db: Session = Depends(get_db)) -> Generator[Session, None, None]:
    with write_transaction(db):
        yield db


Db = Annotated[Session, Depends(get_db)]
WriteDb = Annotated[Session, Depends(get_write_db)]


def get_or_404(db: Session, model: type[T], row_id: int, message: str) -> T:
    row = db.get(model, row_id)
    if row is None:
        raise err("NOT_FOUND", message)
    return row


def add_row(db: Session, model: type[T], **kw: Any) -> T:
    row = model(**kw)
    db.add(row)
    db.flush()
    return row


def list_rows(
    db: Session, model: type[T], order_by: Any, limit: int | None = None, **filters: Any
) -> list[T]:
    stmt = select(model).order_by(order_by)
    for key, value in filters.items():
        if value is not None:
            stmt = stmt.where(getattr(model, key) == value)
    return list(db.scalars(stmt.limit(limit) if limit else stmt).all())


def count_rows(db: Session, *conds: Any) -> int:
    return int(db.scalar(select(func.count()).where(*conds)) or 0)


def notify(
    db: Session, user_id: int, type_: str, title: str, content: str = "",
    related_id: int | None = None,
) -> None:
    db.add(Notification(user_id=user_id, type=type_, title=title, content=content,
                        related_id=related_id, is_read=False, created_at_ms=now_ms()))


def audit(
    db: Session, actor_id: int, action: str, target_type: str, target_id: int, **details: Any
) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, target_type=target_type, target_id=target_id,
                    detail=json.dumps(details, ensure_ascii=False, sort_keys=True),
                    created_at_ms=now_ms()))
