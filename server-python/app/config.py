"""配置中心：所有可运行参数集中于此，禁止在业务代码中散落魔法数字。"""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ROOM_BOOKING_", env_file=BASE_DIR / ".env", extra="ignore"
    )

    # ---- 持久化 ----
    database_url: str = f"sqlite:///{BASE_DIR / 'room_booking.db'}"

    # ---- 认证安全 ----
    jwt_secret: str = "dev-only-secret-change-me-before-production-2026"
    jwt_algorithm: str = "HS256"
    token_expire_hours: int = 24
    password_hash_iterations: int = 200_000

    # 演示账号密码（仅 seed / 本地联调使用）
    demo_password: str = "123456"

    # 生产环境应显式列出前端域名，逗号分隔
    cors_origins: str = "*"

    # ---- 预约规则 ----
    max_duration_hours: int = 8
    min_lead_hours: int = 2
    max_advance_days: int = 14
    open_hour: int = 8
    close_hour: int = 22

    # ---- 增强规则 ----
    max_active_reservations: int = 10  # 单人同时最多活跃预约（防占坑）
    violation_blacklist_threshold: int = 3  # 累计违规达到阈值即限制预约
    pending_expire_hours: int = 24  # 待审批超时自动处理
    auto_promote_waitlist: bool = True  # 时段释放后自动转正候补

    @field_validator("jwt_secret")
    @classmethod
    def _check_jwt_secret(cls, v: str) -> str:
        if len(v.encode("utf-8")) < 32:
            raise ValueError("jwt_secret 至少需要 32 字节，请用环境变量覆盖")
        return v

    @field_validator("password_hash_iterations")
    @classmethod
    def _check_iterations(cls, v: int) -> int:
        if v < 100_000:
            raise ValueError("PBKDF2 迭代次数不应低于 100000")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
