"""Environment configuration alignment and secret masking tests."""

from __future__ import annotations

from pathlib import Path

from app.core.config import Settings


def test_server_env_example_variables_map_to_settings_fields() -> None:
    env_example = Path(__file__).resolve().parents[3] / ".env.example"
    server_keys = {
        line.split("=", 1)[0].strip()
        for line in env_example.read_text(encoding="utf-8").splitlines()
        if line.strip()
        and not line.lstrip().startswith("#")
        and not line.startswith("NEXT_PUBLIC_")
    }
    setting_keys = {field.upper() for field in Settings.model_fields}

    assert server_keys <= setting_keys


def test_settings_reads_environment_and_masks_secrets(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://medclarity:db-secret-value@localhost:5432/db"
    )
    monkeypatch.setenv("LANGUAGE_MODEL_API_KEY", "llm-secret-value")
    monkeypatch.setenv("FEATURE_PRESCRIPTION_PHOTO", "true")

    settings = Settings(_env_file=None)

    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"
    assert settings.feature_prescription_photo is True
    assert settings.database_url is not None
    assert settings.database_url.get_secret_value().endswith("@localhost:5432/db")
    assert settings.language_model_api_key is not None
    assert settings.language_model_api_key.get_secret_value() == "llm-secret-value"
    dumped = repr(settings) + settings.model_dump_json()
    assert "db-secret-value" not in dumped
    assert "llm-secret-value" not in dumped


def test_pinned_speech_recognition_and_queue_settings_load_and_mask_secrets(
    monkeypatch,
) -> None:
    monkeypatch.setenv("SPEECH_RECOGNITION_PROVIDER", "synthetic-asr")
    monkeypatch.setenv("SPEECH_RECOGNITION_MODEL_ID", "asr-fixture-v1")
    monkeypatch.setenv("SPEECH_RECOGNITION_MODEL_VERSION", "2026-12-01")
    monkeypatch.setenv("SPEECH_RECOGNITION_API_KEY", "asr-secret-value")
    monkeypatch.setenv(
        "SPEECH_RECOGNITION_ENDPOINT", "https://asr.example.invalid/v1/transcribe"
    )
    monkeypatch.setenv("SPEECH_RECOGNITION_LANGUAGE", "en-NG")
    monkeypatch.setenv("SPEECH_RECOGNITION_TEMPERATURE", "0.0")
    monkeypatch.setenv("SPEECH_RECOGNITION_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("SPEECH_RECOGNITION_MAX_OUTPUT_TOKENS", "16384")
    monkeypatch.setenv("TRANSCRIPTION_MAX_ATTEMPTS", "4")
    monkeypatch.setenv("TRANSCRIPTION_BACKOFF_BASE_SECONDS", "2.5")
    monkeypatch.setenv("TRANSCRIPTION_WORKER_POLL_SECONDS", "1.5")

    settings = Settings(_env_file=None)

    assert settings.speech_recognition_provider == "synthetic-asr"
    assert settings.speech_recognition_model_id == "asr-fixture-v1"
    assert settings.speech_recognition_model_version == "2026-12-01"
    assert settings.speech_recognition_endpoint == (
        "https://asr.example.invalid/v1/transcribe"
    )
    assert settings.speech_recognition_language == "en-NG"
    assert settings.speech_recognition_temperature == 0.0
    assert settings.speech_recognition_timeout_seconds == 12.5
    assert settings.speech_recognition_max_output_tokens == 16384
    assert settings.transcription_max_attempts == 4
    assert settings.transcription_backoff_base_seconds == 2.5
    assert settings.transcription_worker_poll_seconds == 1.5
    assert settings.speech_recognition_api_key is not None
    assert settings.speech_recognition_api_key.get_secret_value() == "asr-secret-value"
    dumped = repr(settings) + settings.model_dump_json()
    assert "asr-secret-value" not in dumped


def test_pinned_language_model_and_extraction_settings_load_and_mask_secrets(
    monkeypatch,
) -> None:
    monkeypatch.setenv("LANGUAGE_MODEL_PROVIDER", "synthetic-llm")
    monkeypatch.setenv("LANGUAGE_MODEL_ID", "llm-fixture-v1")
    monkeypatch.setenv("LANGUAGE_MODEL_VERSION", "2026-12-01")
    monkeypatch.setenv("LANGUAGE_MODEL_API_KEY", "llm-secret-value")
    monkeypatch.setenv("LANGUAGE_MODEL_ENDPOINT", "https://llm.example.invalid/v1/generate")
    monkeypatch.setenv("LANGUAGE_MODEL_TEMPERATURE", "0.1")
    monkeypatch.setenv("LANGUAGE_MODEL_TOP_P", "0.95")
    monkeypatch.setenv("LANGUAGE_MODEL_MAX_OUTPUT_TOKENS", "1024")
    monkeypatch.setenv("LANGUAGE_MODEL_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("EXTRACTION_MAX_ATTEMPTS", "4")
    monkeypatch.setenv("EXTRACTION_BACKOFF_BASE_SECONDS", "2.5")
    monkeypatch.setenv("EXTRACTION_WORKER_POLL_SECONDS", "1.5")

    settings = Settings(_env_file=None)

    assert settings.language_model_provider == "synthetic-llm"
    assert settings.language_model_id == "llm-fixture-v1"
    assert settings.language_model_version == "2026-12-01"
    assert settings.language_model_endpoint == "https://llm.example.invalid/v1/generate"
    assert settings.language_model_temperature == 0.1
    assert settings.language_model_top_p == 0.95
    assert settings.language_model_max_output_tokens == 1024
    assert settings.language_model_timeout_seconds == 12.5
    assert settings.extraction_max_attempts == 4
    assert settings.extraction_backoff_base_seconds == 2.5
    assert settings.extraction_worker_poll_seconds == 1.5
    assert settings.language_model_api_key is not None
    assert settings.language_model_api_key.get_secret_value() == "llm-secret-value"
    dumped = repr(settings) + settings.model_dump_json()
    assert "llm-secret-value" not in dumped


def test_explanation_queue_settings_load_with_defaults_and_env_overrides(
    monkeypatch,
) -> None:
    defaults = Settings(_env_file=None)
    assert defaults.explanation_max_attempts == 3
    assert defaults.explanation_backoff_base_seconds == 5.0
    assert defaults.explanation_worker_poll_seconds == 2.0

    monkeypatch.setenv("EXPLANATION_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("EXPLANATION_BACKOFF_BASE_SECONDS", "1.25")
    monkeypatch.setenv("EXPLANATION_WORKER_POLL_SECONDS", "0.5")
    settings = Settings(_env_file=None)
    assert settings.explanation_max_attempts == 5
    assert settings.explanation_backoff_base_seconds == 1.25
    assert settings.explanation_worker_poll_seconds == 0.5


def test_follow_up_and_emergency_settings_load_with_defaults_and_env_overrides(
    monkeypatch,
) -> None:
    defaults = Settings(_env_file=None)
    assert defaults.follow_up_max_attempts == 3
    assert defaults.follow_up_backoff_base_seconds == 0.1
    assert defaults.follow_up_latency_budget_seconds == 10.0
    assert defaults.follow_up_max_requests_per_minute == 20
    assert defaults.follow_up_max_concurrent_requests == 3
    assert defaults.follow_up_concurrency_retry_after_seconds == 1
    assert defaults.emergency_number == "112"

    monkeypatch.setenv("FOLLOW_UP_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("FOLLOW_UP_BACKOFF_BASE_SECONDS", "0.25")
    monkeypatch.setenv("FOLLOW_UP_LATENCY_BUDGET_SECONDS", "8")
    monkeypatch.setenv("FOLLOW_UP_MAX_REQUESTS_PER_MINUTE", "5")
    monkeypatch.setenv("FOLLOW_UP_MAX_CONCURRENT_REQUESTS", "1")
    monkeypatch.setenv("FOLLOW_UP_CONCURRENCY_RETRY_AFTER_SECONDS", "2")
    monkeypatch.setenv("EMERGENCY_NUMBER", " 199 ")
    settings = Settings(_env_file=None)
    assert settings.follow_up_max_attempts == 2
    assert settings.follow_up_backoff_base_seconds == 0.25
    assert settings.follow_up_latency_budget_seconds == 8.0
    assert settings.follow_up_max_requests_per_minute == 5
    assert settings.follow_up_max_concurrent_requests == 1
    assert settings.follow_up_concurrency_retry_after_seconds == 2
    assert settings.emergency_number == "199"


def test_emergency_number_rejects_empty_or_overlong_values(monkeypatch) -> None:
    import pytest
    from pydantic import ValidationError

    for value in ("", "   ", "1" * 33):
        monkeypatch.setenv("EMERGENCY_NUMBER", value)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)
