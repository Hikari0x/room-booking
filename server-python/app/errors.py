"""结构化错误码：每个失败分支对应稳定的机器可读 code，便于前端与监控消费。"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AppError(Exception):
    code: str
    message: str
    status: int = 400
    details: dict[str, Any] = field(default_factory=dict)


def conflict(message: str = "该时段已被占用", **details: Any) -> AppError:
    return AppError("TIME_CONFLICT", message, 409, details)


def validation(message: str, **details: Any) -> AppError:
    return AppError("VALIDATION_ERROR", message, 400, details)


def forbidden(message: str = "无权操作该资源", **details: Any) -> AppError:
    return AppError("FORBIDDEN", message, 403, details)


def unauthorized(message: str = "请先登录") -> AppError:
    return AppError("UNAUTHORIZED", message, 401)


def not_found(message: str = "资源不存在") -> AppError:
    return AppError("NOT_FOUND", message, 404)


def invalid_transition(message: str) -> AppError:
    return AppError("INVALID_TRANSITION", message, 409)


def blacklisted(message: str = "账号已被限制预约", **details: Any) -> AppError:
    return AppError("BLACKLISTED", message, 403, details)


def quota_exceeded(message: str, **details: Any) -> AppError:
    return AppError("QUOTA_EXCEEDED", message, 409, details)


def idempotency_conflict(message: str = "幂等键已被不同请求使用", **details: Any) -> AppError:
    return AppError("IDEMPOTENCY_CONFLICT", message, 409, details)
