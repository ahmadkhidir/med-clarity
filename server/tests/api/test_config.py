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
