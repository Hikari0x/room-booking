"""配置中心：所有可运行参数集中于此，禁止业务代码散落魔法数字。"""

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ROOM_BOOKING_", env_file=BASE_DIR / ".env", extra="ignore"
    )

    production: bool = False
    database_url: str = f"sqlite:///{BASE_DIR / 'room_booking.db'}"
    jwt_secret: str = "dev-only-secret-change-me-before-production-2026"
    jwt_algorithm: str = "HS256"
    token_expire_hours: int = 24
    password_hash_iterations: int = 200_000
    demo_password: str = "123456"
    cors_origins: str = "*"
    max_duration_hours: int = 8
    min_lead_hours: int = 2
    max_advance_days: int = 14
    open_hour: int = 8
    close_hour: int = 22
    max_active_reservations: int = 10
    violation_blacklist_threshold: int = 3
    pending_expire_hours: int = 24
    auto_promote_waitlist: bool = True

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        """校验密钥强度、哈希迭代与生产模式强约束。"""
        problems = []
        if len(self.jwt_secret.encode("utf-8")) < 32:
            problems.append("jwt_secret 至少需要 32 字节")
        if self.password_hash_iterations < 100_000:
            problems.append("password_hash_iterations 不应低于 100000")
        if self.production:
            defaults = type(self).model_fields
            for field, label, hint in [("jwt_secret", "ROOM_BOOKING_JWT_SECRET", "随机密钥"),
                                       ("demo_password", "ROOM_BOOKING_DEMO_PASSWORD", "强口令")]:
                value = getattr(self, field).lower()
                if value == defaults[field].default or any(
                    p in value for p in ("replace-with", "change-me")
                ):
                    problems.append(f"{label} 必须替换为{hint}")
            origins = {o.strip() for o in self.cors_origins.split(",") if o.strip()}
            if not origins or "*" in origins:
                problems.append("ROOM_BOOKING_CORS_ORIGINS 必须显式列出前端域名")
        if problems:
            prefix = "生产模式配置不合规：" if self.production else "配置不合规："
            raise ValueError(prefix + "；".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
