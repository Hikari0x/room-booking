"""FastAPI 入口：路由只做参数转换与响应组装，业务规则全部交给 service 层。"""

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from . import admin_service, notification_service, service, stats_service
from .auth import authenticate, current_user, issue_token, require_admin
from .config import get_settings
from .database import get_db as db_dep
from .database import init_db, write_transaction
from .enums import Permission, ReservationStatus, ResourceType
from .errors import AppError, not_found, validation
from .idempotency import IdempotencyMiddleware
from .models import Reservation, Resource, User
from .permissions import assert_permission
from .schemas import (
    BusySlot,
    DecisionIn,
    DelegateIn,
    DelegateOut,
    LoginIn,
    NotificationOut,
    ReservationCreate,
    ReservationOut,
    ResourceDetail,
    ResourceOut,
    StatsOut,
    TemplateCreate,
    TemplateOut,
    TokenOut,
    UserCreate,
    UserOut,
    UserUpdate,
    ViolationOut,
)

settings = get_settings()
app = FastAPI(title="校园资源预约系统 API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)
app.add_middleware(IdempotencyMiddleware)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
    )


@app.exception_handler(RequestValidationError)
async def request_validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "请求参数不合法",
                "details": {"errors": exc.errors()},
            }
        },
    )


def _to_reservation_out(db: Session, row: Reservation) -> ReservationOut:
    resource = db.get(Resource, row.resource_id)
    applicant = db.get(User, row.applicant_id)
    return ReservationOut(
        id=row.id,
        resource_id=row.resource_id,
        resource_name=resource.name if resource else "",
        applicant_id=row.applicant_id,
        applicant_name=applicant.name if applicant else "",
        start_ms=row.start_ms,
        end_ms=row.end_ms,
        status=ReservationStatus(row.status),
        note=row.note or "",
        reason=row.reason or "",
        created_at_ms=row.created_at_ms,
        reviewed_by=row.reviewed_by,
        reviewed_at_ms=row.reviewed_at_ms,
    )


# ---------------- 健康与认证 ----------------


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/auth/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(db_dep)) -> TokenOut:
    user = authenticate(db, payload.username, payload.password)
    return TokenOut(access_token=issue_token(user), user=UserOut.model_validate(user))


@app.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut.model_validate(user)


# ---------------- 资源 ----------------


@app.get("/resources", response_model=list[ResourceOut])
def resources(
    type: ResourceType | None = Query(default=None),
    keyword: str | None = Query(default=None),
    department: str | None = Query(default=None),
    db: Session = Depends(db_dep),
    _: object = Depends(current_user),
) -> list[ResourceOut]:
    rows = service.list_resources(db)
    if type is not None:
        rows = [r for r in rows if r.type == type.value]
    if keyword:
        kw = keyword.strip().lower()
        rows = [r for r in rows if kw in r.name.lower() or kw in r.location.lower()]
    if department:
        rows = [r for r in rows if department in r.department]
    return [ResourceOut.model_validate(r) for r in rows]


@app.get("/resources/{resource_id}", response_model=ResourceDetail)
def resource_detail(
    resource_id: int,
    from_ms: int | None = Query(default=None),
    to_ms: int | None = Query(default=None),
    db: Session = Depends(db_dep),
    _: object = Depends(current_user),
) -> ResourceDetail:
    resource = service.get_resource(db, resource_id)
    slots = [
        BusySlot(start_ms=s, end_ms=e)
        for s, e in service.busy_slots(db, resource_id, from_ms, to_ms)
    ]
    return ResourceDetail(**ResourceOut.model_validate(resource).model_dump(), busy_slots=slots)


@app.get("/resources/{resource_id}/delegations", response_model=list[DelegateOut])
def get_delegations(
    resource_id: int,
    db: Session = Depends(db_dep),
    _: User = Depends(require_admin),
) -> list[DelegateOut]:
    return admin_service.list_delegations(db, resource_id)


@app.post("/resources/{resource_id}/delegations", response_model=DelegateOut, status_code=201)
def add_delegation(
    resource_id: int,
    payload: DelegateIn,
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> DelegateOut:
    with write_transaction(db):
        return admin_service.add_delegation(db, admin, resource_id, payload.admin_id)


@app.delete("/resources/{resource_id}/delegations/{admin_id}", status_code=204)
def remove_delegation(
    resource_id: int,
    admin_id: int,
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> Response:
    with write_transaction(db):
        admin_service.remove_delegation(db, admin, resource_id, admin_id)
    return Response(status_code=204)


# ---------------- 预约 ----------------


@app.post("/reservations", response_model=ReservationOut, status_code=201)
def create_reservation(
    payload: ReservationCreate,
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> ReservationOut:
    with write_transaction(db):
        row = service.create_reservation(db, user, payload)
        db.flush()
        result = _to_reservation_out(db, row)
    return result


@app.get("/reservations/mine", response_model=list[ReservationOut])
def my_reservations(
    status: ReservationStatus | None = Query(default=None),
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> list[ReservationOut]:
    rows = service.list_my_reservations(db, user, status)
    return [_to_reservation_out(db, r) for r in rows]


@app.get("/reservations/{reservation_id}", response_model=ReservationOut)
def reservation_detail(
    reservation_id: int,
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> ReservationOut:
    row = db.get(Reservation, reservation_id)
    if row is None:
        raise not_found("预约不存在")
    if user.role != "super_admin" and row.applicant_id != user.id:
        raise not_found("预约不存在")
    return _to_reservation_out(db, row)


@app.post("/reservations/{reservation_id}/cancel", response_model=ReservationOut)
def cancel_reservation(
    reservation_id: int,
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> ReservationOut:
    with write_transaction(db):
        row = service.cancel_reservation(db, user, reservation_id)
        result = _to_reservation_out(db, row)
    return result


# ---------------- 审批 ----------------


@app.get("/approvals/pending", response_model=list[ReservationOut])
def pending_approvals(
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> list[ReservationOut]:
    rows = service.list_approvals(db, admin, ReservationStatus.PENDING)
    return [_to_reservation_out(db, r) for r in rows]


@app.get("/approvals/history", response_model=list[ReservationOut])
def approval_history(
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> list[ReservationOut]:
    rows = service.list_reviewed_by(db, admin.id)
    return [_to_reservation_out(db, r) for r in rows]


@app.post("/approvals/{reservation_id}/approve", response_model=ReservationOut)
def approve(
    reservation_id: int,
    payload: DecisionIn,
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> ReservationOut:
    with write_transaction(db):
        row = service.decide_reservation(db, admin, reservation_id, ReservationStatus.APPROVED)
        db.flush()
        result = _to_reservation_out(db, row)
    return result


@app.post("/approvals/{reservation_id}/reject", response_model=ReservationOut)
def reject(
    reservation_id: int,
    payload: DecisionIn,
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> ReservationOut:
    if not payload.reason.strip():
        raise validation("驳回必须填写原因")
    with write_transaction(db):
        row = service.decide_reservation(
            db, admin, reservation_id, ReservationStatus.REJECTED, payload.reason
        )
        db.flush()
        result = _to_reservation_out(db, row)
    return result


# ---------------- 用户管理 ----------------


@app.get("/users", response_model=list[UserOut])
def list_users(
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> list[UserOut]:
    assert_permission(admin, Permission.USER_MANAGE)
    return [UserOut.model_validate(u) for u in admin_service.list_users(db)]


@app.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> UserOut:
    with write_transaction(db):
        row = admin_service.create_user(db, admin, payload)
        result = UserOut.model_validate(row)
    return result


@app.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> UserOut:
    with write_transaction(db):
        row = admin_service.update_user(db, admin, user_id, payload)
        result = UserOut.model_validate(row)
    return result


# ---------------- 违规 ----------------


@app.get("/violations", response_model=list[ViolationOut])
def list_violations(
    user_id: int | None = Query(default=None),
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> list[ViolationOut]:
    assert_permission(admin, Permission.USER_MANAGE)
    return [ViolationOut.model_validate(v) for v in admin_service.list_violations(db, user_id)]


@app.post("/violations", response_model=ViolationOut, status_code=201)
def record_violation(
    user_id: int = Query(gt=0),
    reason: str = Query(min_length=1, max_length=200),
    reservation_id: int | None = Query(default=None),
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> ViolationOut:
    with write_transaction(db):
        row = admin_service.record_violation(db, admin, user_id, reason, reservation_id)
        result = ViolationOut.model_validate(row)
    return result


@app.post("/admin/expire-pending")
def expire_pending(
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> dict[str, int]:
    with write_transaction(db):
        count = notification_service.expire_pending(db, admin.id)
    return {"expired": count}


# ---------------- 周期模板 ----------------


@app.get("/templates", response_model=list[TemplateOut])
def list_templates(
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> list[TemplateOut]:
    return [TemplateOut.model_validate(t) for t in admin_service.list_templates(db, user)]


@app.post("/templates", response_model=TemplateOut, status_code=201)
def create_template(
    payload: TemplateCreate,
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> TemplateOut:
    with write_transaction(db):
        row = admin_service.create_template(db, user, payload)
        result = TemplateOut.model_validate(row)
    return result


@app.delete("/templates/{template_id}", status_code=204)
def delete_template(
    template_id: int,
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> Response:
    with write_transaction(db):
        admin_service.delete_template(db, user, template_id)
    return Response(status_code=204)


# ---------------- 通知 ----------------


@app.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    unread_only: bool = Query(default=False),
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> list[NotificationOut]:
    rows = notification_service.list_notifications(db, user.id, unread_only)
    return [NotificationOut.model_validate(n) for n in rows]


@app.get("/notifications/unread-count")
def unread_count(
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> dict[str, int]:
    return {"count": notification_service.unread_count(db, user.id)}


@app.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> NotificationOut:
    with write_transaction(db):
        row = notification_service.mark_read(db, user.id, notification_id)
        result = NotificationOut.model_validate(row)
    return result


@app.post("/notifications/read-all")
def mark_all_notifications_read(
    db: Session = Depends(db_dep),
    user: User = Depends(current_user),
) -> dict[str, int]:
    with write_transaction(db):
        count = notification_service.mark_all_read(db, user.id)
    return {"marked": count}


# ---------------- 统计与报表 ----------------


@app.get("/stats")
def stats(
    window_days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> StatsOut:
    return stats_service.get_stats(db, admin, window_days)


@app.get("/stats/export.csv")
def export_csv(
    window_days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(db_dep),
    admin: User = Depends(require_admin),
) -> Response:
    content = stats_service.export_reservations_csv(db, admin, window_days)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=reservations.csv"},
    )
