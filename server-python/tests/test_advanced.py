"""增强能力测试：候补队列、权限、委托、违规黑名单、通知、统计、幂等。"""

from conftest import iso, login, tomorrow_ms

from app.config import get_settings
from app.database import SessionLocal
from app.enums import ReservationStatus, Role
from app.models import Delegation, Reservation, User
from app.security import hash_password, verify_password

# ---------------- 地基：密码哈希 ----------------


def test_password_is_hashed_not_plaintext():
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(username="liming").first()
        assert user is not None
        assert user.password_hash != get_settings().demo_password
        assert user.password_hash.startswith("pbkdf2_sha256$")
        assert verify_password(get_settings().demo_password, user.password_hash)
        assert not verify_password("wrong-password", user.password_hash)
    finally:
        db.close()


def test_hash_salt_unique():
    a = hash_password("same-password")
    b = hash_password("same-password")
    assert a != b  # 随机盐导致不同哈希
    assert verify_password("same-password", a)
    assert verify_password("same-password", b)


# ---------------- 权限体系 ----------------


def test_three_roles_login(client):
    for username, role in [("liming", "user"), ("admin", "admin"), ("root", "super_admin")]:
        h = login(client, username)
        me = client.get("/me", headers=h).json()
        assert me["role"] == role
        assert "department" in me


def test_user_cannot_manage_users(client):
    user_h = login(client, "liming")
    resp = client.get("/users", headers=user_h)
    assert resp.status_code == 403


def test_super_admin_can_manage_users(client):
    root_h = login(client, "root")
    resp = client.get("/users", headers=root_h)
    assert resp.status_code == 200
    assert len(resp.json()) >= 4


def test_create_user_and_duplicate(client):
    root_h = login(client, "root")
    created = client.post(
        "/users",
        json={
            "name": "测试用户",
            "username": "testuser001",
            "password": "secret123",
            "role": "user",
            "department": "测试学院",
        },
        headers=root_h,
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "user"
    dup = client.post(
        "/users",
        json={"name": "重名", "username": "testuser001", "password": "secret123"},
        headers=root_h,
    )
    assert dup.status_code == 400
    assert dup.json()["error"]["code"] == "VALIDATION_ERROR"


def test_admin_cannot_create_super_admin(client):
    admin_h = login(client, "admin")
    resp = client.post(
        "/users",
        json={
            "name": "越权",
            "username": "evil001",
            "password": "secret123",
            "role": "super_admin",
        },
        headers=admin_h,
    )
    assert resp.status_code == 403


# ---------------- 委托授权 ----------------


def _create_admin(username: str) -> int:
    with SessionLocal() as db:
        user = db.query(User).filter_by(username=username).first()
        if user is None:
            user = User(
                name=username,
                username=username,
                role=Role.ADMIN.value,
                password_hash=hash_password(get_settings().demo_password),
                department="教务处",
                active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        return int(user.id)


def test_delegation_enables_approval(client):
    # 所有 db 操作在短连接内完成并关闭，再调用 client，避免与 app 写事务争抢 SQLite 锁
    second_id = _create_admin("secondadmin")
    with SessionLocal() as db:
        db.query(Delegation).filter_by(resource_id=1, admin_id=second_id).delete()
        db.commit()

    admin_h = login(client, "admin")
    resp = client.post("/resources/1/delegations", json={"admin_id": second_id}, headers=admin_h)
    assert resp.status_code == 201, resp.text
    listing = client.get("/resources/1/delegations", headers=admin_h).json()
    assert any(d["admin_id"] == second_id for d in listing)
    resp = client.delete(f"/resources/1/delegations/{second_id}", headers=admin_h)
    assert resp.status_code == 204


# ---------------- 候补队列 ----------------


def _create_user(username: str) -> User:
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(username=username).first()
        if user is None:
            user = User(
                name=username,
                username=username,
                role=Role.USER.value,
                password_hash=hash_password(get_settings().demo_password),
                department="测试",
                active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        return user
    finally:
        db.close()


def test_waitlist_on_conflict_and_promote_on_cancel(client):
    # 资源0 明天 09-11 已有 approved（seed），用另一用户申请重叠时段申请候补
    waiter_h = login(client, "zhanghua")
    payload = {
        "resource_id": 1,
        "start_at": iso(tomorrow_ms(9, 30)),
        "end_at": iso(tomorrow_ms(10, 30)),
        "note": "候补测试",
        "allow_waitlist": True,
    }
    resp = client.post("/reservations", json=payload, headers=waiter_h)
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "waitlisted"

    # 冲突但未申请候补 -> 409
    no_wait = {**payload, "allow_waitlist": False}
    resp2 = client.post("/reservations", json=no_wait, headers=waiter_h)
    assert resp2.status_code == 409
    assert resp2.json()["error"]["code"] == "TIME_CONFLICT"

    # 取消占用预约（liming 的 approved，id 通过列表找）-> 候补应转正
    liming_h = login(client, "liming")
    mine = client.get("/reservations/mine", headers=liming_h).json()
    approved = next(r for r in mine if r["status"] == "approved" and r["resource_id"] == 1)
    cancelled = client.post(f"/reservations/{approved['id']}/cancel", headers=liming_h)
    assert cancelled.status_code == 200

    # 时段释放后，资源1 上至少有一条候补被 FIFO 转正（seed 中已有的更早候补优先）
    with SessionLocal() as db:
        promoted = (
            db.query(Reservation)
            .filter_by(resource_id=1, status=ReservationStatus.PENDING.value)
            .filter(Reservation.start_ms < tomorrow_ms(11))
            .count()
        )
    assert promoted >= 1, "取消占用后应有候补转为 pending"


# ---------------- 违规黑名单 ----------------


def test_violation_blacklist_blocks_booking(client):
    root_h = login(client, "root")
    user = _create_user("blacklist_user")
    # 记录达到阈值的违规
    threshold = get_settings().violation_blacklist_threshold
    for i in range(threshold):
        resp = client.post(
            "/violations",
            params={"user_id": user.id, "reason": f"违规{i}"},
            headers=root_h,
        )
        assert resp.status_code == 201, resp.text
    # 被拉黑用户尝试预约 -> 403
    h = login(client, "blacklist_user")
    resp = client.post(
        "/reservations",
        json={
            "resource_id": 2,
            "start_at": iso(tomorrow_ms(10)),
            "end_at": iso(tomorrow_ms(11)),
        },
        headers=h,
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "BLACKLISTED"


# ---------------- 通知 ----------------


def test_notification_generated_on_approval(client):
    # 用 admin 审批 liming 的一条 pending，申请人应收到通知
    admin_h = login(client, "admin")
    pending = client.get("/approvals/pending", headers=admin_h).json()
    target = next(r for r in pending if r["applicant_name"] == "张华同学")
    before = client.get("/notifications/unread-count", headers=login(client, "zhanghua")).json()[
        "count"
    ]
    approved = client.post(f"/approvals/{target['id']}/approve", json={}, headers=admin_h)
    assert approved.status_code == 200
    after = client.get("/notifications/unread-count", headers=login(client, "zhanghua")).json()[
        "count"
    ]
    assert after == before + 1
    # 标记已读
    notifs = client.get("/notifications", headers=login(client, "zhanghua")).json()
    unread = next(n for n in notifs if not n["is_read"])
    read = client.post(f"/notifications/{unread['id']}/read", headers=login(client, "zhanghua"))
    assert read.status_code == 200
    assert read.json()["is_read"] is True


# ---------------- 统计与报表 ----------------


def test_stats_and_csv_export(client):
    admin_h = login(client, "admin")
    stats = client.get("/stats", headers=admin_h)
    assert stats.status_code == 200
    body = stats.json()
    assert "summary" in body and "occupancy" in body
    assert body["summary"]["total_reservations"] >= 5
    assert len(body["occupancy"]) >= 1

    csv_resp = client.get("/stats/export.csv", headers=admin_h)
    assert csv_resp.status_code == 200
    assert "resource,applicant" in csv_resp.text

    # 普通用户不能看统计
    assert client.get("/stats", headers=login(client, "liming")).status_code == 403


# ---------------- 幂等 ----------------


def test_idempotency_key_replays(client):
    h = login(client, "zhanghua")
    headers = {**h, "Idempotency-Key": "idem-test-key-001"}
    payload = {
        "resource_id": 3,
        "start_at": iso(tomorrow_ms(11)),
        "end_at": iso(tomorrow_ms(12)),
        "note": "幂等测试",
    }
    first = client.post("/reservations", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    second = client.post("/reservations", json=payload, headers=headers)
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]  # 回放同一资源
    assert second.headers.get("Idempotent-Replayed") == "true"


def test_idempotency_key_conflict_on_different_body(client):
    h = login(client, "zhanghua")
    headers = {**h, "Idempotency-Key": "idem-test-key-002"}
    client.post(
        "/reservations",
        json={"resource_id": 3, "start_at": iso(tomorrow_ms(12)), "end_at": iso(tomorrow_ms(13))},
        headers=headers,
    )
    different = client.post(
        "/reservations",
        json={"resource_id": 3, "start_at": iso(tomorrow_ms(13)), "end_at": iso(tomorrow_ms(14))},
        headers=headers,
    )
    assert different.status_code == 409
    assert different.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
