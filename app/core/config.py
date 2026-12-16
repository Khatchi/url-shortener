from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    test_database_url: str | None = None
    base_url: str = "http://localhost:8000"

    environment: Literal["development", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    enable_docs: bool | None = None
    cors_origins: list[str] = Field(default_factory=list)

    allow_private_urls: bool = False
    dns_timeout_seconds: float = Field(default=2.0, gt=0)

    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=200)
    db_pool_recycle: int = Field(default=1800, ge=60)
    db_command_timeout: float = Field(default=10.0, gt=0)

    redis_url: str | None = None
    redis_socket_timeout: float = Field(default=1.0, gt=0)
    cache_ttl_seconds: int = Field(default=300, ge=1)

    rate_limit_enabled: bool = True
    rate_limit_create_per_minute: int = Field(default=30, ge=1)
    rate_limit_redirect_per_minute: int = Field(default=300, ge=1)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("BASE_URL must be a valid HTTP or HTTPS URL")
        return value

    @property
    def docs_enabled(self) -> bool:
        if self.enable_docs is not None:
            return self.enable_docs
        return self.environment != "production"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
