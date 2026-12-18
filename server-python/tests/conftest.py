import os
import tempfile
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DB_PATH = os.path.join(tempfile.gettempdir(), "room_booking_test.db")
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

os.environ["ROOM_BOOKING_DATABASE_URL"] = f"sqlite:///{DB_PATH}"

from app.database import get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

_TEST_ENGINE = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
# 表结构来自唯一真相源 Base.metadata，测试与生产共用同一份定义
init_db(_TEST_ENGINE)
seed()
_TEST_SESSION = sessionmaker(bind=_TEST_ENGINE, autoflush=False, expire_on_commit=False)


def override_get_db():
    db = _TEST_SESSION()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as c:
        yield c


def login(client: TestClient, username: str = "liming") -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": "123456"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def tomorrow_ms(hour: int, minute: int = 0) -> int:
    from datetime import datetime, timedelta, timezone

    cst = timezone(timedelta(hours=8))
    now = datetime.now(tz=cst)
    day = (now + timedelta(days=1)).date()
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=cst)
    return int(local.timestamp() * 1000)


def iso(ms: int) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")
