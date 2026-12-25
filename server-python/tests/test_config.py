"""生产模式配置校验测试：确保上线漏配从结构上无法发生。"""

import pytest
from pydantic import ValidationError

from app.config import Settings

VALID_PRODUCTION = {
    "production": True,
    "jwt_secret": "a-real-random-secret-with-48-bytes-minimum-ok",
    "cors_origins": "https://booking.example.edu.cn",
    "demo_password": "a-strong-password-2026",
}


def test_dev_mode_allows_defaults() -> None:
    settings = Settings()
    assert settings.production is False
    assert settings.cors_origins == "*"


def test_production_mode_rejects_defaults() -> None:
    with pytest.raises(ValidationError, match="生产模式配置不合规"):
        Settings(production=True)


def test_production_mode_rejects_placeholders() -> None:
    with pytest.raises(ValidationError, match="生产模式配置不合规"):
        Settings(
            production=True,
            jwt_secret="replace-with-generated-random-secret",
            cors_origins="https://booking.example.edu.cn",
            demo_password="replace-with-strong-password",
        )


def test_production_mode_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            production=True,
            jwt_secret=VALID_PRODUCTION["jwt_secret"],
            cors_origins="https://a.example.edu.cn, *",
            demo_password=VALID_PRODUCTION["demo_password"],
        )


def test_production_mode_accepts_explicit_config() -> None:
    settings = Settings(**VALID_PRODUCTION)
    assert settings.production is True
    assert settings.token_expire_hours == 24
