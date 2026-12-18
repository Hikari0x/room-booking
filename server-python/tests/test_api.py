from conftest import iso, login, tomorrow_ms

from app.domain_rules import now_ms


def test_login_and_me(client):
    headers = login(client)
    resp = client.get("/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["username"] == "liming"
    assert resp.json()["role"] == "user"


def test_login_wrong_password(client):
    resp = client.post("/auth/login", json={"username": "admin", "password": "wrong"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHORIZED"


def test_resources_list_and_detail(client):
    headers = login(client)
    resp = client.get("/resources", headers=headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 10
    detail = client.get(f"/resources/{resp.json()[0]['id']}", headers=headers)
    assert detail.status_code == 200
    assert "busy_slots" in detail.json()


def test_resource_filter(client):
    headers = login(client)
    lab = client.get("/resources?type=lab", headers=headers).json()
    assert len(lab) == 2
    kw = client.get("/resources?keyword=图书馆", headers=headers).json()
    assert len(kw) == 2


def test_create_ok_and_conflict(client):
    headers = login(client)
    payload = {
        "resource_id": 1,
        "start_at": iso(tomorrow_ms(13)),
        "end_at": iso(tomorrow_ms(14)),
        "note": "测试预约",
    }
    resp = client.post("/reservations", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "pending"

    # 与刚创建的 pending 重叠 -> 拒绝
    overlap = client.post(
        "/reservations",
        json={
            "resource_id": 1,
            "start_at": iso(tomorrow_ms(13, 30)),
            "end_at": iso(tomorrow_ms(14, 30)),
        },
        headers=headers,
    )
    assert overlap.status_code == 409
    assert overlap.json()["error"]["code"] == "TIME_CONFLICT"

    # 首尾相接 -> 允许
    adjacent = client.post(
        "/reservations",
        json={
            "resource_id": 1,
            "start_at": iso(tomorrow_ms(14)),
            "end_at": iso(tomorrow_ms(15)),
        },
        headers=headers,
    )
    assert adjacent.status_code == 201, adjacent.text


def test_duration_and_lead_validation(client):
    headers = login(client)
    too_long = client.post(
        "/reservations",
        json={
            "resource_id": 2,
            "start_at": iso(tomorrow_ms(9)),
            "end_at": iso(tomorrow_ms(9 + 9)),
        },
        headers=headers,
    )
    assert too_long.status_code == 400
    assert "8" in too_long.json()["error"]["message"]

    # 1 小时后开始，违反提前 2 小时规则（需确保落在开放时段内）
    too_soon = client.post(
        "/reservations",
        json={
            "resource_id": 2,
            "start_at": iso(now_ms() + 60 * 60 * 1000),
            "end_at": iso(now_ms() + 2 * 60 * 60 * 1000),
        },
        headers=headers,
    )
    assert too_soon.status_code == 400
    assert "2" in too_soon.json()["error"]["message"]


def test_open_hour_validation(client):
    headers = login(client)
    too_early = client.post(
        "/reservations",
        json={
            "resource_id": 3,
            "start_at": iso(tomorrow_ms(7)),
            "end_at": iso(tomorrow_ms(8)),
        },
        headers=headers,
    )
    assert too_early.status_code == 400
    assert (
        "开放" in too_early.json()["error"]["message"]
        or "预约" in too_early.json()["error"]["message"]
    )


def test_admin_approval_and_ownership(client):
    admin_headers = login(client, "admin")
    user_headers = login(client, "liming")

    pending = client.get("/approvals/pending", headers=admin_headers).json()
    assert len(pending) >= 2

    # 普通用户不能审批
    denied = client.post(f"/approvals/{pending[0]['id']}/approve", json={}, headers=user_headers)
    assert denied.status_code == 403

    # 管理员审批通过
    approved = client.post(f"/approvals/{pending[0]['id']}/approve", json={}, headers=admin_headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    # 二次审批 -> 状态机拒绝
    again = client.post(f"/approvals/{pending[0]['id']}/approve", json={}, headers=admin_headers)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "INVALID_TRANSITION"


def test_reject_requires_reason(client):
    admin_headers = login(client, "admin")
    pending = client.get("/approvals/pending", headers=admin_headers).json()
    rid = pending[-1]["id"]
    no_reason = client.post(f"/approvals/{rid}/reject", json={"reason": ""}, headers=admin_headers)
    assert no_reason.status_code == 400
    with_reason = client.post(
        f"/approvals/{rid}/reject", json={"reason": "测试驳回"}, headers=admin_headers
    )
    assert with_reason.status_code == 200
    assert with_reason.json()["status"] == "rejected"


def test_cancel_and_permission(client):
    user_headers = login(client, "liming")
    other_headers = login(client, "zhanghua")

    mine = client.get("/reservations/mine", headers=user_headers).json()
    approved = next(r for r in mine if r["status"] == "approved")

    # 非本人取消 -> 403
    denied = client.post(f"/reservations/{approved['id']}/cancel", headers=other_headers)
    assert denied.status_code == 403

    ok = client.post(f"/reservations/{approved['id']}/cancel", headers=user_headers)
    assert ok.status_code == 200
    assert ok.json()["status"] == "cancelled"

    # 取消后时段释放
    freed = client.post(
        "/reservations",
        json={
            "resource_id": approved["resource_id"],
            "start_at": approved["start_at"]
            if "start_at" in approved
            else iso(approved["start_ms"]),
            "end_at": iso(approved["end_ms"]),
        },
        headers=other_headers,
    )
    assert freed.status_code == 201, freed.text


def test_no_auth(client):
    assert client.get("/resources").status_code == 401
    assert client.get("/approvals/pending").status_code == 401
