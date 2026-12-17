"""Environment-backed server configuration.

Every variable in the server section of `.env.example` maps to one field below. Secrets are held
as `SecretStr` so accidental formatting or serialization cannot expose them (NFR-019).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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

    # Explicit browser origins allowed to call the API cross-origin. Empty means no explicit
    # allowlist was configured, so non-production runs fall back to local loopback origins and
    # production fails closed (see `app.core.cors`).
    cors_allowed_origins: Annotated[list[str], NoDecode] = []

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
    speech_recognition_model_version: str | None = None
    speech_recognition_api_key: SecretStr | None = None
    speech_recognition_endpoint: str | None = None
    speech_recognition_language: str = "en"
    speech_recognition_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    speech_recognition_timeout_seconds: float = Field(default=30.0, gt=0)
    # Reasoning output can exhaust small budgets (FEAT-003, NFR-024); the adapter floors this.
    speech_recognition_max_output_tokens: int = Field(default=16384, ge=1, le=32768)
    transcription_max_attempts: int = Field(default=3, ge=1, le=20)
    transcription_backoff_base_seconds: float = Field(default=5.0, gt=0)
    transcription_worker_poll_seconds: float = Field(default=2.0, gt=0)
    language_model_provider: str | None = None
    language_model_id: str | None = None
    language_model_version: str | None = None
    language_model_api_key: SecretStr | None = None
    language_model_endpoint: str | None = None
    language_model_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    language_model_top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    language_model_max_output_tokens: int = Field(default=2048, ge=1, le=32768)
    language_model_timeout_seconds: float = Field(default=30.0, gt=0)
    extraction_max_attempts: int = Field(default=3, ge=1, le=20)
    extraction_backoff_base_seconds: float = Field(default=5.0, gt=0)
    extraction_worker_poll_seconds: float = Field(default=2.0, gt=0)
    explanation_max_attempts: int = Field(default=3, ge=1, le=20)
    explanation_backoff_base_seconds: float = Field(default=5.0, gt=0)
    explanation_worker_poll_seconds: float = Field(default=2.0, gt=0)
    # Explanation translation is synchronous and bounded (FEAT-007, NFR-005).
    translation_max_attempts: int = Field(default=3, ge=1, le=10)
    translation_backoff_base_seconds: float = Field(default=0.1, ge=0.0, le=5.0)
    # Follow-up answers are synchronous and bounded by the NFR-004 latency budget (FEAT-006).
    follow_up_max_attempts: int = Field(default=3, ge=1, le=10)
    follow_up_backoff_base_seconds: float = Field(default=0.1, ge=0.0, le=5.0)
    follow_up_latency_budget_seconds: float = Field(default=10.0, gt=0)
    follow_up_max_requests_per_minute: int = Field(default=20, ge=1, le=240)
    follow_up_max_concurrent_requests: int = Field(default=3, ge=1, le=20)
    follow_up_concurrency_retry_after_seconds: int = Field(default=1, ge=0, le=300)
    emergency_number: str = "112"
    speech_synthesis_provider: str | None = None
    speech_synthesis_model_id: str | None = None
    speech_synthesis_api_key: SecretStr | None = None
    speech_synthesis_endpoint: str | None = None
    speech_synthesis_timeout_seconds: float = Field(default=30.0, gt=0)
    policy_version: str | None = None

    openfda_api_base_url: str = "https://api.fda.gov"
    neml_source_url: str | None = None

    feature_prototype_access: bool = False
    feature_prescription_photo: bool = False
    feature_consultation_history: bool = False
    feature_settings_preferences: bool = False

    @field_validator("emergency_number", mode="before")
    @classmethod
    def _normalize_emergency_number(cls, value: object) -> object:
        """Keep the configured local emergency number as a short non-empty string."""
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized or len(normalized) > 32:
                raise ValueError(
                    "EMERGENCY_NUMBER must be a non-empty value of at most 32 characters"
                )
            return normalized
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        """Accept lowercase log levels from local `.env` files."""
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _parse_cors_allowed_origins(cls, value: object) -> object:
        """Parse a comma-separated env value into explicit origins and reject wildcards."""
        if isinstance(value, str):
            raw_items = value.split(",")
        elif isinstance(value, list | tuple):
            raw_items = [str(item) for item in value]
        else:
            return value
        origins: list[str] = []
        for item in raw_items:
            origin = item.strip().rstrip("/")
            if not origin:
                continue
            if origin == "*":
                raise ValueError("CORS_ALLOWED_ORIGINS must list explicit origins, not '*'")
            origins.append(origin)
        return origins


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
