from functools import lru_cache
from typing import Any
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import os


class Settings(BaseSettings):

    # ==========================================================
    # APP CONFIG
    # ==========================================================
    APP_NAME: str = "CRON-JOB-FOR-DAILY-REPORT"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # ==========================================================
    # DATABASE CONFIG
    # ==========================================================
    DATABASE_URL: str
    DATABASE_POOL_MIN: int = 2
    DATABASE_POOL_MAX: int = 10

    # ==========================================================
    # REPORTS CONFIG
    # ==========================================================
    REPORTS_DIR: str = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "reports")
    )

    # ==========================================================
    # FAQ / VECTOR PIPELINE CONFIG
    # ==========================================================
    # Where uploaded FAQ PDFs are saved before ingestion. Kept separate
    # from REPORTS_DIR since these are source documents, not generated
    # report output.
    FAQ_UPLOADS_DIR: str = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "faq_uploads")
    )
    # Reject uploads above this size before ever touching disk.
    FAQ_UPLOAD_MAX_BYTES: int = 20 * 1024 * 1024  # 20 MB

    # ==========================================================
    # VALIDATORS
    # ==========================================================
    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip().lower()

            if normalized in {"release", "prod", "production", "false", "0", "no", "off"}:
                return False

            if normalized in {"debug", "dev", "development", "true", "1", "yes", "on"}:
                return True

        return value

    # ==========================================================
    # Pydantic CONFIG
    # ==========================================================
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


# Create directory AFTER settings load (clean way)
def _ensure_reports_dir(path: str):
    os.makedirs(path, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    _ensure_reports_dir(settings.REPORTS_DIR)
    _ensure_reports_dir(settings.FAQ_UPLOADS_DIR)
    return settings


settings = get_settings()