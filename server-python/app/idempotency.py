"""幂等中间件：对携带 Idempotency-Key 的写请求缓存首次响应。

同一用户 + 同一 key + 同一 path 的重复请求直接回放首次响应；
不同请求体复用同一 key 返回 409。杜绝网络重试导致的重复预约/重复审批。
"""

import hashlib
from collections.abc import Awaitable, Callable
from typing import Any, cast

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from .config import get_settings
from .database import SessionLocal
from .domain_rules import now_ms
from .errors import AppError
from .models import IdempotencyKey

_IDEMPOTENT_METHODS = {"POST", "PATCH", "DELETE"}


def _hash_body(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class IdempotencyMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self.ttl_ms = get_settings().token_expire_hours * 3_600_000

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        key = request.headers.get("idempotency-key")
        if not key or request.method not in _IDEMPOTENT_METHODS:
            return await call_next(request)

        body = await request.body()
        request_hash = _hash_body(body)
        user_id = self._user_id_from_token(request)

        # 短连接查缓存，绝不在持有连接时跨越 call_next（否则与业务写事务争抢 SQLite 写锁）
        cached = self._lookup(key, user_id, request_hash)
        if cached is not None:
            return cached

        response: Any = await call_next(request)
        if response.status_code < 500 and user_id is not None:
            payload = b"".join([chunk async for chunk in response.body_iterator])
            self._store(key, user_id, request.url.path, request_hash, response, payload)
            return Response(
                content=payload,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )
        return cast(Response, response)

    def _lookup(self, key: str, user_id: int | None, request_hash: str) -> Response | None:
        db = SessionLocal()
        try:
            cached = db.get(IdempotencyKey, key)
            if cached is None:
                return None
            if cached.user_id == user_id and cached.request_hash == request_hash:
                return Response(
                    content=cached.response_json,
                    status_code=cached.status_code,
                    media_type="application/json",
                    headers={"Idempotent-Replayed": "true"},
                )
            # 中间件在异常处理器之外，必须直接构造响应
            return JSONResponse(
                status_code=409,
                content={
                    "error": {
                        "code": "IDEMPOTENCY_CONFLICT",
                        "message": "幂等键已被不同请求使用",
                        "details": {},
                    }
                },
            )
        finally:
            db.close()

    @staticmethod
    def _store(
        key: str,
        user_id: int,
        endpoint: str,
        request_hash: str,
        response: Any,
        payload: bytes,
    ) -> None:
        db = SessionLocal()
        try:
            record = IdempotencyKey(
                key=key[:128],
                user_id=user_id,
                endpoint=endpoint,
                request_hash=request_hash,
                response_json=payload.decode("utf-8"),
                status_code=response.status_code,
                created_at_ms=now_ms(),
            )
            db.add(record)
            db.commit()
        finally:
            db.close()

    @staticmethod
    def _user_id_from_token(request: Request) -> int | None:
        from .auth import decode_token

        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return None
        try:
            payload = decode_token(auth.removeprefix("Bearer ").strip())
            return int(payload.get("sub", 0)) or None
        except (AppError, ValueError, TypeError):
            return None
