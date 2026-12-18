"""契约测试：OpenAPI schema 自动生成且包含预期端点。

防止路由被误删/改名而单元测试未覆盖；schema 是前后端契约的机器可读来源。
"""


from app.main import app

EXPECTED_PATHS = {
    "/auth/login",
    "/me",
    "/resources",
    "/resources/{resource_id}",
    "/reservations",
    "/reservations/mine",
    "/reservations/{reservation_id}/cancel",
    "/approvals/pending",
    "/approvals/history",
    "/users",
    "/notifications",
    "/notifications/unread-count",
    "/stats",
    "/stats/export.csv",
    "/templates",
}


def test_openapi_generates():
    schema = app.openapi()
    assert "openapi" in schema
    assert "paths" in schema


def test_expected_paths_present():
    paths = set(app.openapi()["paths"])
    missing = EXPECTED_PATHS - paths
    assert not missing, f"缺失端点：{missing}"


def test_reservation_create_contract():
    schema = app.openapi()
    post = schema["paths"]["/reservations"]["post"]
    body_ref = post["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    model_name = body_ref.split("/")[-1]
    props = schema["components"]["schemas"][model_name]["properties"]
    assert {"resource_id", "start_at", "end_at", "allow_waitlist"} <= set(props)


def test_health_no_auth():
    paths = app.openapi()["paths"]
    assert "/health" in paths
