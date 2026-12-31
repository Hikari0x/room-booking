"""FastAPI 入口：HTTP 依赖鉴权、幂等中间件、异常转换与路由声明。"""

import hashlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any

# 支持直接执行 `python app/main.py`（IDE 以脚本方式启动时无父包）
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "app"

import jwt
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from starlette.types import Message, Receive, Scope, Send

from . import models, schemas, service
from .config import get_settings
from .database import Db, SessionLocal, WriteDb, get_or_404, init_db, list_rows
from .domain import AppError, assert_permission, decode_token, err, now_ms, verify_password

settings = get_settings()
_IDEMPOTENT_METHODS = {"POST", "PATCH", "DELETE"}


def issue_token(user: models.User) -> str:
    payload = {"sub": str(user.id), "role": user.role,
               "exp": datetime.now(tz=timezone.utc) + timedelta(hours=settings.token_expire_hours)}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def current_user(db: Db, authorization: str | None = Header(default=None)) -> models.User:
    if not authorization or not authorization.startswith("Bearer "):
        raise err("UNAUTHORIZED")
    user_id = decode_token(authorization.removeprefix("Bearer ").strip()).get("sub")
    user = db.get(models.User, int(user_id)) if user_id else None
    if user is None or not user.active:
        raise err("UNAUTHORIZED", "用户不存在或已停用")
    return user


Actor = Annotated[models.User, Depends(current_user)]


def require_admin(user: Actor) -> models.User:
    if user.role not in (models.Role.ADMIN.value, models.Role.SUPER_ADMIN.value):
        raise err("FORBIDDEN", "仅管理员可执行此操作")
    return user


Admin = Annotated[models.User, Depends(require_admin)]


def authenticate(db: Db, username: str, password: str) -> models.User:
    user = db.scalars(select(models.User).where(models.User.username == username)).first()
    if user is None or not user.active or not verify_password(password, user.password_hash):
        raise err("UNAUTHORIZED", "用户名或密码错误")
    return user


class IdempotencyMiddleware:
    """纯 ASGI：下游响应与写事务完成后再落幂等记录，避免争抢 SQLite 写锁。"""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        key = request.headers.get("idempotency-key")
        if not key or request.method not in _IDEMPOTENT_METHODS:
            await self.app(scope, receive, send)
            return

        body = await request.body()
        request_hash = hashlib.sha256(body).hexdigest()
        auth = request.headers.get("authorization", "")
        user_id = None
        if auth.startswith("Bearer "):
            try:
                token = decode_token(auth.removeprefix("Bearer ").strip())
                user_id = int(token.get("sub", 0)) or None
            except (AppError, ValueError, TypeError):
                pass

        with SessionLocal() as db:
            cached = db.get(models.IdempotencyKey, key)
        if cached is not None:
            if cached.user_id == user_id and cached.request_hash == request_hash:
                await Response(cached.response_json, status_code=cached.status_code,
                               media_type="application/json",
                               headers={"Idempotent-Replayed": "true"})(scope, receive, send)
                return
            e = err("IDEMPOTENCY_CONFLICT")
            await JSONResponse(status_code=409, content={"error": {
                "code": e.code, "message": e.message, "details": e.details}})(scope, receive, send)
            return

        replayed, status_code, payload = False, 500, b""

        async def replay_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        async def capture(message: Message) -> None:
            nonlocal status_code, payload
            if message["type"] == "http.response.start":
                status_code = message["status"]
            elif message["type"] == "http.response.body":
                payload += message.get("body", b"")
            await send(message)

        await self.app(scope, replay_receive, capture)
        if status_code < 500 and user_id is not None:
            with SessionLocal() as db:
                db.execute(sqlite_insert(models.IdempotencyKey).values(
                    key=key[:128], user_id=user_id, endpoint=request.url.path,
                    request_hash=request_hash, response_json=payload.decode("utf-8"),
                    status_code=status_code, created_at_ms=now_ms()).prefix_with("OR IGNORE"))
                db.commit()


app = FastAPI(title="校园资源预约系统 API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"], allow_headers=["*"], allow_credentials=True,
)
app.add_middleware(IdempotencyMiddleware)


app.on_event("startup")(init_db)


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": {
        "code": exc.code, "message": exc.message, "details": exc.details}})


@app.exception_handler(RequestValidationError)
async def request_validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    e = err("VALIDATION_ERROR", "请求参数不合法", errors=exc.errors())
    return JSONResponse(status_code=e.status, content={"error": {
        "code": e.code, "message": e.message, "details": e.details}})


def _out(model: type[Any], rows: list[Any]) -> list[Any]:
    return [model.model_validate(r) for r in rows]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/auth/login")
def login(payload: schemas.LoginIn, db: Db) -> schemas.TokenOut:
    user = authenticate(db, payload.username, payload.password)
    return schemas.TokenOut(access_token=issue_token(user),
                            user=schemas.UserOut.model_validate(user))


@app.get("/me")
def me(user: Actor) -> schemas.UserOut:
    return schemas.UserOut.model_validate(user)


@app.get("/resources")
def resources(db: Db, _: Actor, type: models.ResourceType | None = Query(None),
              keyword: str | None = Query(None), department: str | None = Query(None)
              ) -> list[schemas.ResourceOut]:
    kw = (keyword or "").strip().lower()
    rows = [r for r in service.list_resources(db)
            if (type is None or r.type == type.value)
            and (not kw or kw in r.name.lower() or kw in r.location.lower())
            and (not department or department in r.department)]
    return _out(schemas.ResourceOut, rows)


@app.get("/resources/{resource_id}")
def resource_detail(resource_id: int, db: Db, _: Actor, from_ms: int | None = Query(None),
                    to_ms: int | None = Query(None)) -> schemas.ResourceDetail:
    resource = get_or_404(db, models.Resource, resource_id, "资源不存在")
    slots = [schemas.BusySlot(start_ms=s, end_ms=e)
             for s, e in service.busy_slots(db, resource_id, from_ms, to_ms)]
    return schemas.ResourceDetail(**schemas.ResourceOut.model_validate(resource).model_dump(),
                                  busy_slots=slots)


@app.get("/resources/{resource_id}/delegations")
def get_delegations(resource_id: int, db: Db, _: Admin) -> list[schemas.DelegateOut]:
    return service.list_delegations(db, resource_id)


@app.post("/resources/{resource_id}/delegations", status_code=201)
def add_delegation(resource_id: int, payload: schemas.DelegateIn, db: WriteDb,
                   admin: Admin) -> schemas.DelegateOut:
    return service.add_delegation(db, admin, resource_id, payload.admin_id)


@app.delete("/resources/{resource_id}/delegations/{admin_id}", status_code=204)
def remove_delegation(resource_id: int, admin_id: int, db: WriteDb, admin: Admin) -> Response:
    service.remove_delegation(db, admin, resource_id, admin_id)
    return Response(status_code=204)


@app.post("/reservations", status_code=201)
def create_reservation(payload: schemas.ReservationCreate, db: WriteDb,
                       user: Actor) -> schemas.ReservationOut:
    return schemas.ReservationOut.model_validate(service.create_reservation(db, user, payload))


@app.get("/reservations/mine")
def my_reservations(db: Db, user: Actor, status: models.ReservationStatus | None = Query(None)
                    ) -> list[schemas.ReservationOut]:
    return _out(schemas.ReservationOut, service.list_my_reservations(db, user, status))


@app.get("/reservations/{reservation_id}")
def reservation_detail(reservation_id: int, db: Db, user: Actor) -> schemas.ReservationOut:
    row = db.get(models.Reservation, reservation_id)
    if row is None or (user.role != "super_admin" and row.applicant_id != user.id):
        raise err("NOT_FOUND", "预约不存在")
    return schemas.ReservationOut.model_validate(row)


@app.post("/reservations/{reservation_id}/cancel")
def cancel_reservation(reservation_id: int, db: WriteDb, user: Actor) -> schemas.ReservationOut:
    return schemas.ReservationOut.model_validate(
        service.cancel_reservation(db, user, reservation_id))


@app.get("/approvals/pending")
def pending_approvals(db: Db, admin: Admin) -> list[schemas.ReservationOut]:
    return _out(schemas.ReservationOut,
                service.list_approvals(db, admin, models.ReservationStatus.PENDING))


@app.get("/approvals/history")
def approval_history(db: Db, admin: Admin) -> list[schemas.ReservationOut]:
    return _out(schemas.ReservationOut, service.list_reviewed_by(db, admin.id))


@app.post("/approvals/{reservation_id}/approve")
def approve(reservation_id: int, _: schemas.DecisionIn, db: WriteDb,
            admin: Admin) -> schemas.ReservationOut:
    return schemas.ReservationOut.model_validate(
        service.decide_reservation(db, admin, reservation_id, models.ReservationStatus.APPROVED))


@app.post("/approvals/{reservation_id}/reject")
def reject(reservation_id: int, payload: schemas.DecisionIn, db: WriteDb,
           admin: Admin) -> schemas.ReservationOut:
    if not payload.reason.strip():
        raise err("VALIDATION_ERROR", "驳回必须填写原因")
    return schemas.ReservationOut.model_validate(service.decide_reservation(
        db, admin, reservation_id, models.ReservationStatus.REJECTED, payload.reason))


@app.get("/users")
def list_users(db: Db, admin: Admin) -> list[schemas.UserOut]:
    assert_permission(admin, models.Permission.USER_MANAGE)
    return _out(schemas.UserOut, list_rows(db, models.User, models.User.id))


@app.post("/users", status_code=201)
def create_user(payload: schemas.UserCreate, db: WriteDb, admin: Admin) -> schemas.UserOut:
    return schemas.UserOut.model_validate(service.create_user(db, admin, payload))


@app.patch("/users/{user_id}")
def update_user(user_id: int, payload: schemas.UserUpdate, db: WriteDb,
                admin: Admin) -> schemas.UserOut:
    return schemas.UserOut.model_validate(service.update_user(db, admin, user_id, payload))


@app.get("/violations")
def list_violations(db: Db, admin: Admin, user_id: int | None = Query(None)
                    ) -> list[schemas.ViolationOut]:
    assert_permission(admin, models.Permission.USER_MANAGE)
    return _out(schemas.ViolationOut, service.list_violations(db, user_id))


@app.post("/violations", status_code=201)
def record_violation(db: WriteDb, admin: Admin, user_id: int = Query(gt=0),
                     reason: str = Query(min_length=1, max_length=200),
                     reservation_id: int | None = Query(None)) -> schemas.ViolationOut:
    return schemas.ViolationOut.model_validate(
        service.record_violation(db, admin, user_id, reason, reservation_id))


@app.post("/admin/expire-pending")
def expire_pending(db: WriteDb, admin: Admin) -> dict[str, int]:
    return {"expired": service.expire_pending(db, admin.id)}


@app.get("/templates")
def list_templates(db: Db, user: Actor) -> list[schemas.TemplateOut]:
    return _out(schemas.TemplateOut, service.list_templates(db, user))


@app.post("/templates", status_code=201)
def create_template(payload: schemas.TemplateCreate, db: WriteDb,
                    user: Actor) -> schemas.TemplateOut:
    return schemas.TemplateOut.model_validate(service.create_template(db, user, payload))


@app.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: int, db: WriteDb, user: Actor) -> Response:
    service.delete_template(db, user, template_id)
    return Response(status_code=204)


@app.get("/notifications")
def list_notifications(db: Db, user: Actor, unread_only: bool = Query(False)
                       ) -> list[schemas.NotificationOut]:
    return _out(schemas.NotificationOut, service.list_notifications(db, user.id, unread_only))


@app.get("/notifications/unread-count")
def unread_count(db: Db, user: Actor) -> dict[str, int]:
    return {"count": service.unread_count(db, user.id)}


@app.post("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, db: WriteDb,
                           user: Actor) -> schemas.NotificationOut:
    return schemas.NotificationOut.model_validate(service.mark_read(db, user.id, notification_id))


@app.post("/notifications/read-all")
def mark_all_notifications_read(db: WriteDb, user: Actor) -> dict[str, int]:
    return {"marked": service.mark_all_read(db, user.id)}


@app.get("/stats")
def stats(db: Db, admin: Admin, window_days: int = Query(30, ge=1, le=365)) -> schemas.StatsOut:
    return service.get_stats(db, admin, window_days)


@app.get("/stats/export.csv")
def export_csv(db: Db, admin: Admin, window_days: int = Query(30, ge=1, le=365)) -> Response:
    return Response(service.export_reservations_csv(db, admin, window_days),
                    media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=reservations.csv"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
