"""SQLite 持久化 + 事务内冲突校验。

关键设计：
1. 表结构唯一真相源是 models.Base.metadata —— 此处不再手写 DDL。
2. 所有写操作在 BEGIN IMMEDIATE 事务内先查占用再插入，
   两个并发请求无法同时通过检查（SQLite 写锁串行化），从结构上杜绝双写冲突。
"""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings
from .models import Base

settings = get_settings()
engine: Engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


@event.listens_for(engine, "connect")
def _enable_sqlite_features(dbapi_connection: Any, _: Any) -> None:
    # 关闭 pysqlite 的隐式 BEGIN，改由 begin 事件显式发出 BEGIN IMMEDIATE，
    # 使每个事务从一开始就拿写锁，'检查冲突 -> 插入' 不会被并发插入打断。
    dbapi_connection.isolation_level = None
    cur = dbapi_connection.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


@event.listens_for(engine, "begin")
def _begin_immediate(conn: Any) -> None:
    conn.exec_driver_sql("BEGIN IMMEDIATE")


def init_db(engine_: Engine | None = None) -> None:
    """从唯一真相源建表（IF NOT EXISTS 语义，幂等）。

    参数 engine_ 便于测试用独立临时库，避免污染生产库。
    """
    Base.metadata.create_all(engine_ or engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def write_transaction(db: Session) -> Generator[Session, None, None]:
    """引擎级 IMMEDIATE 使所有事务从开始就持写锁，检查+写入不会被并发插入打断。

    依赖层（鉴权查询用户）可能已开启事务，这里复用它并在结束时统一提交。
    """
    if not db.in_transaction():
        db.begin()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
