"""Application settings, loaded from environment variables (or a .env file).

Secrets (API token, bot tokens, storage keys) only ever come from the environment.
Connector configs stored in the database reference secrets by env-var *name*.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_prefix="TINSIGHT_"
    )

    app_name: str = "T-Insight"
    environment: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"

    # Database (SQLAlchemy async URL, psycopg 3 driver)
    database_url: str = "postgresql+psycopg://tinsight:tinsight@localhost:5432/tinsight"
    database_pool_size: int = 5
    database_echo: bool = False
    # Disable server-side prepared statements (needed behind PgBouncer transaction pooling).
    database_disable_prepared_statements: bool = False

    # Management API bearer token. Required: the app refuses to start without it.
    api_token: SecretStr = Field(default=SecretStr(""))

    # Object storage
    storage_backend: Literal["local", "minio"] = "local"
    storage_local_root: str = "../storage"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: SecretStr = Field(default=SecretStr(""))
    minio_secret_key: SecretStr = Field(default=SecretStr(""))
    minio_bucket: str = "t-insight"
    minio_secure: bool = False

    # Server-side directory that telegram_json_import watch_dir values are resolved under.
    import_watch_root: str = "../storage/inbox"

    # Upload limits
    max_upload_bytes: int = 50 * 1024 * 1024

    # Scheduler. Enable in exactly one process.
    scheduler_enabled: bool = True
    integrity_check_hour: int = 3
    stale_run_minutes: int = 60
    retry_backoff_seconds: int = 60

    # Serves a synthetic REST API under {api_prefix}/mock for REST connector testing.
    enable_mock_api: bool = False

    # CORS origins for the frontend dev server
    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
