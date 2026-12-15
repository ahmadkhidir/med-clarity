"""Environment-backed server configuration.

Every variable in the server section of `.env.example` maps to one field below. Secrets are held
as `SecretStr` so accidental formatting or serialization cannot expose them (NFR-019).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables and optional `.env` files."""

    model_config = SettingsConfigDict(
        # Commands run from `server/`, so the repository-root `.env` is one directory up.
        # Values in the environment always take precedence over these files.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    log_level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"] = "INFO"

    database_url: SecretStr | None = None

    object_storage_endpoint: str = "http://localhost:9000"
    object_storage_region: str = "eu-frankfurt-1"
    object_storage_bucket_audio: str = "medclarity-audio"
    object_storage_bucket_photos: str = "medclarity-photos"
    object_storage_access_key: SecretStr | None = None
    object_storage_secret_key: SecretStr | None = None

    session_key_pepper: SecretStr | None = None
    consultation_link_signing_key: SecretStr | None = None

    speech_recognition_provider: str | None = None
    speech_recognition_model_id: str | None = None
    speech_recognition_api_key: SecretStr | None = None
    language_model_provider: str | None = None
    language_model_id: str | None = None
    language_model_api_key: SecretStr | None = None
    speech_synthesis_provider: str | None = None
    speech_synthesis_model_id: str | None = None
    speech_synthesis_api_key: SecretStr | None = None
    policy_version: str | None = None

    openfda_api_base_url: str = "https://api.fda.gov"
    neml_source_url: str | None = None

    feature_prototype_access: bool = False
    feature_prescription_photo: bool = False
    feature_consultation_history: bool = False
    feature_settings_preferences: bool = False

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        """Accept lowercase log levels from local `.env` files."""
        if isinstance(value, str):
            return value.strip().upper()
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
