"""真实 HTTP 端到端验证：对运行中的服务发起请求，打印每步真实响应。

运行：.venv/bin/python verify_live.py
"""


import json
from datetime import datetime, timedelta, timezone

import httpx

BASE = "http://127.0.0.1:8000"
CST = timezone(timedelta(hours=8))
client = httpx.Client(base_url=BASE, timeout=10)


def show(label: str, resp: httpx.Response) -> None:
    try:
        body = json.dumps(resp.json(), ensure_ascii=False)
    except Exception:
        body = resp.text
    print(f"[{resp.status_code}] {label}: {body[:300]}")


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def day_ms(ahead: int, hour: int) -> int:
    now = datetime.now(tz=CST)
    d = (now + timedelta(days=ahead)).date()
    return int(datetime(d.year, d.month, d.day, hour, tzinfo=CST).timestamp() * 1000)


def login(username: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": "123456"})
    show(f"登录 {username}", resp)
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def main() -> None:
    print("=" * 70)
    show("健康检查", client.get("/health"))

    user_h = login("liming")
    admin_h = login("admin")
    root_h = login("root")
    other_h = login("zhanghua")

    show("当前用户(/me) 含院系", client.get("/me", headers=user_h))
    resources = client.get("/resources", headers=user_h)
    show("资源列表", resources)

    rid = resources.json()[1]["id"]
    show("资源详情(含占用时段)", client.get(f"/resources/{rid}", headers=user_h))

    # ---- 基础预约链路 ----
    payload = {
        "resource_id": rid,
        "start_at": iso(day_ms(2, 9)),
        "end_at": iso(day_ms(2, 10)),
        "note": "端到端验证预约",
    }
    created = client.post("/reservations", json=payload, headers=user_h)
    show("新建预约", created)
    assert created.status_code == 201, created.text
    res_id = created.json()["id"]

    conflict = client.post("/reservations", json=payload, headers=other_h)
    show("同一时段重复预约(应 409)", conflict)
    assert conflict.status_code == 409

    denied = client.post(f"/approvals/{res_id}/approve", json={}, headers=user_h)
    show("普通用户审批(应 403)", denied)
    assert denied.status_code == 403

    approved = client.post(f"/approvals/{res_id}/approve", json={}, headers=admin_h)
    show("管理员审批通过", approved)
    assert approved.status_code == 200

    again = client.post(f"/approvals/{res_id}/approve", json={}, headers=admin_h)
    show("重复审批(应 409)", again)
    assert again.status_code == 409

    # 审批后申请人应收到通知
    unread = client.get("/notifications/unread-count", headers=user_h)
    show("申请人未读通知数(应>=1)", unread)
    assert unread.json()["count"] >= 1

    cancelled = client.post(f"/reservations/{res_id}/cancel", headers=user_h)
    show("申请人取消预约", cancelled)
    assert cancelled.status_code == 200

    freed = client.post("/reservations", json=payload, headers=other_h)
    show("取消后重新预约(应 201)", freed)
    assert freed.status_code == 201

    # ---- 候补队列 ----
    wait_payload = {
        "resource_id": rid,
        "start_at": iso(day_ms(3, 14)),
        "end_at": iso(day_ms(3, 15)),
        "note": "候补验证",
        "allow_waitlist": True,
    }
    first = client.post("/reservations", json=wait_payload, headers=user_h)
    show("首次预约(应 201 pending)", first)
    assert first.status_code == 201
    waitlisted = client.post("/reservations", json=wait_payload, headers=other_h)
    show("冲突转候补(应 201 waitlisted)", waitlisted)
    assert waitlisted.status_code == 201
    assert waitlisted.json()["status"] == "waitlisted"

    # ---- 幂等 ----
    idem_headers = {**other_h, "Idempotency-Key": "live-idem-key-001"}
    idem_payload = {
        "resource_id": rid,
        "start_at": iso(day_ms(4, 9)),
        "end_at": iso(day_ms(4, 10)),
    }
    r1 = client.post("/reservations", json=idem_payload, headers=idem_headers)
    r2 = client.post("/reservations", json=idem_payload, headers=idem_headers)
    show("幂等重放(应同一 id)", r2)
    assert r1.json()["id"] == r2.json()["id"]
    assert r2.headers.get("Idempotent-Replayed") == "true"

    # ---- 权限与管理 ----
    show("普通用户列用户(应 403)", client.get("/users", headers=user_h))
    users = client.get("/users", headers=root_h)
    show("超管列用户", users)
    assert users.status_code == 200

    new_user = client.post(
        "/users",
        json={"name": "验证用户", "username": "liveuser", "password": "secret123",
              "role": "user", "department": "验证学院"},
        headers=root_h,
    )
    show("超管创建用户", new_user)
    assert new_user.status_code == 201

    # ---- 委托 ----
    admins = [u for u in users.json() if u["role"] == "admin"]
    if admins:
        admin_id = admins[0]["id"]
        dele = client.post(f"/resources/{rid}/delegations", json={"admin_id": admin_id}, headers=admin_h)
        show("负责人委托审批权", dele)
        assert dele.status_code == 201
        client.delete(f"/resources/{rid}/delegations/{admin_id}", headers=admin_h)

    # ---- 统计与报表 ----
    stats = client.get("/stats", headers=admin_h)
    show("统计看板", stats)
    assert stats.status_code == 200
    csv = client.get("/stats/export.csv", headers=admin_h)
    show("CSV 报表", csv)
    assert csv.status_code == 200 and "resource,applicant" in csv.text

    show("管理员审批待办", client.get("/approvals/pending", headers=admin_h))
    print("=" * 70)
    print("ALL_LIVE_CHECKS_PASSED")


if __name__ == "__main__":
    main()
