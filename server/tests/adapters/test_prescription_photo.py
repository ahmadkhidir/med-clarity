"""Pinned prescription-photo adapter configuration, request, and outcome tests (FEAT-010)."""

from __future__ import annotations

import base64
import json
import urllib.error
from dataclasses import dataclass, field

import pytest
from pydantic import SecretStr

from app.adapters.prescription_photo import (
    HttpPrescriptionPhotoAdapter,
    PrescriptionPhotoConfig,
    PrescriptionPhotoConfigurationError,
    PrescriptionPhotoMalformedOutput,
    PrescriptionPhotoProviderUnavailable,
    PrescriptionPhotoRateLimit,
    PrescriptionPhotoRefusal,
    PrescriptionPhotoTimeout,
    build_prescription_photo_adapter,
)
from app.core.config import Settings

SECRET_KEY = "photo-secret-key-value-marker"
PHOTO_BYTES = b"\xff\xd8\xff\xe0PATIENT_PHOTO_SECRET_MARKER"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "language_model_provider": "synthetic-muse",
        "language_model_id": "muse-ember-fixture-v1",
        "language_model_version": "2026-12-01",
        "language_model_api_key": SecretStr(SECRET_KEY),
        "language_model_endpoint": "https://llm.example.invalid/v1/responses",
        "language_model_temperature": 0.0,
        "language_model_timeout_seconds": 9.0,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@dataclass
class FakeResponse:
    body: bytes
    status: int = 200

    def read(self) -> bytes:
        return self.body

    def close(self) -> None:
        pass


@dataclass
class FakeOpener:
    response: FakeResponse | None = None
    error: Exception | None = None
    requests: list[object] = field(default_factory=list)
    timeouts: list[float] = field(default_factory=list)

    def __call__(self, request: object, *, timeout: float) -> FakeResponse:
        self.requests.append(request)
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def _adapter(opener: FakeOpener) -> HttpPrescriptionPhotoAdapter:
    return HttpPrescriptionPhotoAdapter(
        PrescriptionPhotoConfig.from_settings(_settings()), opener=opener
    )


def _medicines_payload() -> bytes:
    return json.dumps(
        {
            "readable": True,
            "medicines": [
                {
                    "medicineName": "Paracetamol",
                    "strength": "500 mg",
                    "printedDose": "One tablet twice daily",
                    "confidence": 0.92,
                }
            ],
        }
    ).encode()


def test_config_reads_shared_pinned_language_model_settings() -> None:
    config = PrescriptionPhotoConfig.from_settings(_settings())
    assert config.provider == "synthetic-muse"
    assert config.model_id == "muse-ember-fixture-v1"
    assert config.timeout_seconds == 9.0
    assert config.api_key.get_secret_value() == SECRET_KEY

    for overrides in (
        {"language_model_provider": None},
        {"language_model_id": "latest"},
        {"language_model_version": ""},
        {"language_model_endpoint": None},
        {"language_model_api_key": None},
        {"language_model_api_key": SecretStr("  ")},
    ):
        with pytest.raises(PrescriptionPhotoConfigurationError) as exc_info:
            PrescriptionPhotoConfig.from_settings(_settings(**overrides))
        assert SECRET_KEY not in str(exc_info.value)

    adapter = build_prescription_photo_adapter(_settings())
    assert isinstance(adapter, HttpPrescriptionPhotoAdapter)


def _responses_payload(text: str) -> bytes:
    payload = {
        "id": "resp_fixture",
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": []},
            {
                "type": "message",
                "content": [{"type": "output_text", "text": text}],
            },
        ],
    }
    return json.dumps(payload).encode()


def test_request_sends_image_part_and_keeps_instructions_separate() -> None:
    opener = FakeOpener(response=FakeResponse(body=_medicines_payload()))
    adapter = _adapter(opener)
    result = adapter.read_photo(
        PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-1"
    )
    assert len(result.medicines) == 1
    assert result.medicines[0].medicine_name == "Paracetamol"
    assert result.medicines[0].confidence == 0.92
    assert opener.timeouts == [9.0]

    request = opener.requests[0]
    headers = {key.lower(): value for key, value in request.headers.items()}  # type: ignore[attr-defined]
    assert headers["authorization"] == f"Bearer {SECRET_KEY}"
    assert headers["user-agent"] == "MedClarity-Server/1.0"
    assert not headers["user-agent"].lower().startswith("python-urllib")
    # Go gateway returns MissingSessionID/400 without x-opencode-session (#131).
    assert headers["x-opencode-session"] == "medclarity-server"
    assert headers["idempotency-key"] == "photo-run-1"

    body = json.loads(request.data)  # type: ignore[attr-defined]
    # Responses wire shape (#131), not the former provider/model_id body.
    assert body["model"] == "muse-ember-fixture-v1"
    assert "model_id" not in body
    assert "idempotency_key" not in body
    assert "system_prompt" not in body
    assert "printed medicine" in body["instructions"]
    # Instructions must declare exact field names, or the model invents name/dose (#131 live).
    assert "medicineName" in body["instructions"]
    assert "printedDose" in body["instructions"]
    assert body["temperature"] == 0.0
    assert body["top_p"] == 1.0
    assert body["max_output_tokens"] == 8192
    assert body["text"] == {"format": {"type": "json_object"}}
    content = body["input"][0]["content"]
    assert len(content) == 1
    image_part = next(part for part in content if part["type"] == "input_image")
    expected_url = "data:image/jpeg;base64," + base64.b64encode(PHOTO_BYTES).decode()
    assert image_part["image_url"] == expected_url
    # Raw photo bytes never appear unencoded in the request body.
    assert b"PATIENT_PHOTO_SECRET_MARKER" not in request.data  # type: ignore[attr-defined]


def test_responses_output_text_payload_is_parsed() -> None:
    text = json.dumps(
        {
            "readable": True,
            "medicines": [
                {
                    "medicineName": "Paracetamol",
                    "strength": "500 mg",
                    "printedDose": "One tablet twice daily",
                    "confidence": 0.92,
                }
            ],
        }
    )
    opener = FakeOpener(response=FakeResponse(body=_responses_payload(text)))
    result = _adapter(opener).read_photo(
        PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-responses"
    )
    assert len(result.medicines) == 1
    assert result.medicines[0].medicine_name == "Paracetamol"

    refusal_body = json.dumps(
        {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "refusal", "refusal": "cannot read"}],
                }
            ],
        }
    ).encode()
    refusal_opener = FakeOpener(response=FakeResponse(body=refusal_body))
    with pytest.raises(PrescriptionPhotoRefusal):
        _adapter(refusal_opener).read_photo(
            PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-refusal"
        )


def test_unreadable_payload_returns_no_medicines() -> None:
    opener = FakeOpener(
        response=FakeResponse(body=json.dumps({"readable": False, "medicines": []}).encode())
    )
    result = _adapter(opener).read_photo(
        PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-2"
    )
    assert result.medicines == ()


@pytest.mark.parametrize(
    "body,error_type",
    [
        (b"not-json", PrescriptionPhotoMalformedOutput),
        (json.dumps({"unexpected": True}).encode(), PrescriptionPhotoMalformedOutput),
        (
            json.dumps(
                {
                    "medicines": [
                        {
                            "medicineName": 123,
                            "strength": "500 mg",
                            "printedDose": "One tablet",
                            "confidence": 0.5,
                        }
                    ]
                }
            ).encode(),
            PrescriptionPhotoMalformedOutput,
        ),
        (json.dumps({"refused": True}).encode(), PrescriptionPhotoRefusal),
    ],
)
def test_malformed_and_refused_payloads_map_to_safe_errors(
    body: bytes, error_type: type[PrescriptionPhotoRefusal] | type[PrescriptionPhotoMalformedOutput]
) -> None:
    opener = FakeOpener(response=FakeResponse(body=body))
    with pytest.raises(error_type) as exc_info:
        _adapter(opener).read_photo(
            PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-3"
        )
    assert "Paracetamol" not in str(exc_info.value)
    assert "PATIENT_PHOTO" not in str(exc_info.value)


@pytest.mark.parametrize(
    "status,error_type",
    [
        (408, PrescriptionPhotoTimeout),
        (429, PrescriptionPhotoRateLimit),
        (400, PrescriptionPhotoRefusal),
        (500, PrescriptionPhotoProviderUnavailable),
    ],
)
def test_http_statuses_map_deterministically(
    status: int, error_type: type[Exception]
) -> None:
    opener = FakeOpener(response=FakeResponse(body=b"{}", status=status))
    with pytest.raises(error_type):
        _adapter(opener).read_photo(
            PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-4"
        )


def test_http_error_and_timeout_outcomes_map_deterministically() -> None:
    http_error = urllib.error.HTTPError(
        "https://llm.example.invalid/v1/responses", 503, "unavailable", {}, None
    )
    opener = FakeOpener(error=http_error)
    with pytest.raises(PrescriptionPhotoProviderUnavailable):
        _adapter(opener).read_photo(
            PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-5"
        )

    timeout_error = urllib.error.URLError(TimeoutError("timed out"))
    opener = FakeOpener(error=timeout_error)
    with pytest.raises(PrescriptionPhotoTimeout):
        _adapter(opener).read_photo(
            PHOTO_BYTES, mime_type="image/jpeg", idempotency_key="photo-run-6"
        )
