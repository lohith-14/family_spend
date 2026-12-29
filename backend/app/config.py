"""Environment-driven application configuration for FamilySpend."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded strictly from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # App
    APP_NAME: str = "FamilySpend API"
    APP_ENV: Literal["development", "testing", "staging", "production"] = "development"
    DEBUG: bool = False
    API_PREFIX: str = "/api"

    # Database (MySQL 8+ in production; e.g. mysql+pymysql://...)
    DATABASE_URL: str = Field(
        ...,
        description="SQLAlchemy database URL. Must be provided via environment variable.",
    )

    # Security / JWT
    JWT_SECRET_KEY: str = Field(
        ...,
        min_length=32,
        description="Secret key used to sign JWT tokens (minimum 32 characters).",
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=1, le=1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=14, ge=1, le=90)
    PASSWORD_RESET_EXPIRE_MINUTES: int = Field(default=30, ge=5, le=120)

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Rate limiting
    AUTH_RATE_LIMIT_MAX_REQUESTS: int = Field(default=20, ge=1)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1)

    # WebSocket
    WS_HEARTBEAT_INTERVAL_SECONDS: int = Field(default=30, ge=5, le=300)

    # Optional Redis (future multi-instance scaling)
    REDIS_URL: str = ""

    # Optional SMTP (password reset emails)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_USE_TLS: bool = True

    # Schema startup flags
    AUTO_CREATE_TABLES: bool = False
    SEED_DEFAULT_CATEGORIES: bool = True

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_algorithm(cls, value: str) -> str:
        allowed = {"HS256", "HS384", "HS512"}
        if value not in allowed:
            raise ValueError(f"Unsupported JWT_ALGORITHM: {value}. Allowed: {allowed}")
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_railway_mysql_url(cls, value: str) -> str:
        # Railway and some providers emit mysql://; SQLAlchemy uses mysql+pymysql://
        if value.startswith("mysql://"):
            return "mysql+pymysql://" + value[len("mysql://") :]
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [item.strip() for item in self.CORS_ORIGINS.split(",") if item.strip()]
        if self.APP_ENV == "production" and "*" in origins:
            raise ValueError("Wildcard CORS_ORIGINS ('*') is not permitted in production.")
        return origins

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
