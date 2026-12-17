"""C-019 explanation translation tests with C-018 read-back (FEAT-007).

The fake pinned language model returns queued structured output only; no test calls a live
provider. Every case asserts the en-NG source is never corrupted by a translation attempt.
"""

from __future__ import annotations

from io import StringIO

from explanation_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    SECRET_QUOTE,
    ScriptedLanguageModel,
    assert_error_envelope,
    grant_dual_consent,
    load_explanation,
    seed_explanation,
    seed_medicine_reference,
    seed_transcript,
    session_headers,
    start_consultation,
)
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.language_model import (
    LanguageModelProviderUnavailable,
    LanguageModelTimeout,
)
from app.models.consultation import ConsentRecord

CONDITION_QUOTE = "You have a chest infection."
MEDICINE_QUOTE = "Take Panadol 500 mg twice daily for 3 days."
REFERENCE_QUOTE = "For pain and fever"
WARNING_QUOTE = "Come back if fever."
PIDGIN_QUOTE = "Na Panadol 500 mg you go take."


def _seed_source(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    medicine_quote: str = MEDICINE_QUOTE,
    medicine_quote_language: str = "en-NG",
) -> str:
    consultation_id, _token = start_consultation(client)
    grant_dual_consent(client, consultation_id)
    seed_transcript(
        session_factory,
        consultation_id,
        segments=[
            {"id": "seg-cond", "text": CONDITION_QUOTE, "start_seconds": 1.0},
            {"id": "seg-med", "text": medicine_quote, "start_seconds": 10.0},
            {"id": "seg-warn", "text": WARNING_QUOTE, "start_seconds": 20.0},
        ],
    )
    seed_medicine_reference(session_factory, uses=REFERENCE_QUOTE)
    seed_explanation(
        session_factory,
        consultation_id,
        status="ready",
        statements=[
            {
                "id": "stmt-cond",
                "section": "condition",
                "text": CONDITION_QUOTE,
                "position": 0,
                "citations": [
                    {
                        "segmentId": "seg-cond",
                        "quote": CONDITION_QUOTE,
                        "quoteStartSeconds": 1.0,
                    }
                ],
            },
            {
                "id": "stmt-med",
                "section": "medicines",
                "text": MEDICINE_QUOTE,
                "position": 0,
                "citations": [
                    {
                        "segmentId": "seg-med",
                        "quote": medicine_quote,
                        "quoteLanguage": medicine_quote_language,
                        "quoteStartSeconds": 10.0,
                    },
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "uses",
                        "quote": REFERENCE_QUOTE,
                    },
                ],
            },
            {
                "id": "stmt-warn",
                "section": "warning_signs",
                "text": "Return if you have a fever.",
                "position": 0,
                "citations": [
                    {
                        "segmentId": "seg-warn",
                        "quote": WARNING_QUOTE,
                        "quoteStartSeconds": 20.0,
                    }
                ],
            },
        ],
    )
    return consultation_id


def _translation_output(
    language: str,
    *,
    medicine_text: str = "Mu Panadol 500 mg lemeji lojoojumo fun ojo 3.",
    medicine_quote: str = MEDICINE_QUOTE,
) -> dict[str, object]:
    """Build a valid fake translation, deliberately returned out of source order."""
    return {
        "schemaVersion": "explanation-translation-v1",
        "language": language,
        "statements": [
            {
                "sourceStatementId": "stmt-warn",
                "section": "warning_signs",
                "position": 0,
                "text": "Pada wa ti o ba ni iba.",
                "citations": [
                    {
                        "segmentId": "seg-warn",
                        "quote": WARNING_QUOTE,
                        "quoteTranslation": "Pada wa ti o ba ni iba.",
                    }
                ],
            },
            {
                "sourceStatementId": "stmt-med",
                "section": "medicines",
                "position": 0,
                "text": medicine_text,
                "citations": [
                    {
                        "segmentId": "seg-med",
                        "quote": medicine_quote,
                        "quoteTranslation": "Mu Panadol 500 mg lemeji lojoojumo fun ojo 3.",
                    },
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "uses",
                        "quote": REFERENCE_QUOTE,
                        "quoteTranslation": "Fun irora ati iba",
                    },
                ],
            },
            {
                "sourceStatementId": "stmt-cond",
                "section": "condition",
                "position": 0,
                "text": "O ni iko ni ayo.",
                "citations": [
                    {
                        "segmentId": "seg-cond",
                        "quote": CONDITION_QUOTE,
                        "quoteTranslation": "O ni iko ni ayo.",
                    }
                ],
            },
        ],
    }


def _post_translation(
    client: TestClient, consultation_id: str, language: str, *, correlation_id: str
) -> object:
    return client.post(
        f"/consultations/{consultation_id}/explanation/translations",
        headers={**session_headers(), "X-Correlation-ID": correlation_id},
        json={"language": language},
    )


def test_translate_creates_ready_version_preserving_citations_and_doses(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id = _seed_source(api_client, session_factory)

    missing_before = api_client.get(
        f"/consultations/{consultation_id}/explanation?language=yo",
        headers=session_headers(),
    )
    assert missing_before.status_code == 404

    language_model.queue(_translation_output("yo"))
    response = _post_translation(
        api_client, consultation_id, "yo", correlation_id="corr-translate-yo"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"explanation", "statements"}
    explanation = body["explanation"]
    assert explanation["consultationId"] == consultation_id
    assert explanation["language"] == "yo"
    assert explanation["status"] == "ready"

    statements = body["statements"]
    assert [statement["section"] for statement in statements] == [
        "condition",
        "medicines",
        "warning_signs",
    ]
    assert [statement["position"] for statement in statements] == [0, 0, 0]
    assert statements[0]["text"] == "O ni iko ni ayo."
    medicine = statements[1]
    assert "Panadol" in medicine["text"]
    assert "500 mg" in medicine["text"]
    assert "3" in medicine["text"]
    transcript_citation, reference_citation = medicine["citations"]
    assert transcript_citation["segmentId"] == "seg-med"
    assert transcript_citation["medicineReferenceId"] is None
    assert transcript_citation["referenceField"] is None
    assert transcript_citation["quote"] == MEDICINE_QUOTE
    assert transcript_citation["quoteTranslation"] == (
        "Mu Panadol 500 mg lemeji lojoojumo fun ojo 3."
    )
    assert transcript_citation["quoteLanguage"] == "en-NG"
    assert transcript_citation["quoteStartSeconds"] == 10.0
    assert reference_citation["segmentId"] is None
    assert reference_citation["quoteStartSeconds"] is None
    assert reference_citation["medicineReferenceId"] == "med-paracetamol"
    assert reference_citation["referenceField"] == "uses"
    assert reference_citation["quote"] == REFERENCE_QUOTE
    assert reference_citation["quoteTranslation"] == "Fun irora ati iba"
    assert reference_citation["quoteLanguage"] is None
    assert statements[2]["citations"][0]["quote"] == WARNING_QUOTE

    assert len(language_model.requests) == 1
    request = language_model.requests[0]
    assert request.data["targetLanguage"] == "yo"
    assert request.data["sourceLanguage"] == "en-NG"
    assert request.idempotency_key == f"explanation:{consultation_id}:yo"
    assert "Preserve every number" in request.system_prompt
    source_ids = {
        str(statement["sourceStatementId"])
        for statement in request.data["statements"]  # type: ignore[attr-defined]
    }
    assert source_ids == {"stmt-cond", "stmt-med", "stmt-warn"}

    # Idempotent: a second request returns the same ready version without a provider call.
    again = _post_translation(
        api_client, consultation_id, "yo", correlation_id="corr-translate-yo-2"
    )
    assert again.status_code == 200, again.text
    assert again.json()["explanation"]["id"] == explanation["id"]
    assert len(language_model.requests) == 1

    # C-018 reads the created version back, and the en-NG source is unchanged.
    read_back = api_client.get(
        f"/consultations/{consultation_id}/explanation?language=yo",
        headers=session_headers(),
    )
    assert read_back.status_code == 200, read_back.text
    assert read_back.json()["explanation"]["id"] == explanation["id"]
    source = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(),
    )
    assert source.status_code == 200, source.text
    source_texts = [statement["text"] for statement in source.json()["statements"]]
    assert MEDICINE_QUOTE in source_texts
    assert source.json()["explanation"]["language"] == "en-NG"


def test_translate_rejects_en_ng_and_unsupported_languages_without_provider_call(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id = _seed_source(api_client, session_factory)

    en_ng = _post_translation(
        api_client, consultation_id, "en-NG", correlation_id="corr-translate-en"
    )
    assert en_ng.status_code == 422, en_ng.text
    assert_error_envelope(en_ng.json(), "corr-translate-en", "validation_error")

    unsupported = _post_translation(
        api_client, consultation_id, "fr", correlation_id="corr-translate-fr"
    )
    assert unsupported.status_code == 422, unsupported.text
    assert_error_envelope(unsupported.json(), "corr-translate-fr", "validation_error")

    missing = api_client.post(
        f"/consultations/{consultation_id}/explanation/translations",
        headers={**session_headers(), "X-Correlation-ID": "corr-translate-empty"},
        json={},
    )
    assert missing.status_code == 422, missing.text
    assert len(language_model.requests) == 0


def test_translate_source_pending_failed_and_missing_states(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    pending_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, pending_id)
    seed_explanation(session_factory, pending_id, status="pending")
    pending = _post_translation(
        api_client, pending_id, "ha", correlation_id="corr-translate-pending"
    )
    assert pending.status_code == 409, pending.text
    assert_error_envelope(pending.json(), "corr-translate-pending", "conflict")

    failed_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, failed_id)
    seed_explanation(session_factory, failed_id, status="failed")
    failed = _post_translation(
        api_client, failed_id, "ha", correlation_id="corr-translate-failed-src"
    )
    assert failed.status_code == 409, failed.text
    assert_error_envelope(failed.json(), "corr-translate-failed-src", "conflict")
    assert failed.json()["error"].get("retryable") is True

    missing_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, missing_id)
    missing = _post_translation(
        api_client, missing_id, "ha", correlation_id="corr-translate-missing-src"
    )
    assert missing.status_code == 404, missing.text
    assert_error_envelope(missing.json(), "corr-translate-missing-src", "not_found")
    assert len(language_model.requests) == 0


def test_translate_returns_existing_ready_version_without_provider_call(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id = _seed_source(api_client, session_factory)
    seed_explanation(
        session_factory,
        consultation_id,
        language="pcm",
        status="ready",
        explanation_id="exp-existing-pcm",
        statements=[
            {
                "id": "stmt-pcm-med",
                "section": "medicines",
                "text": "Existing Pidgin statement.",
                "position": 0,
                "citations": [
                    {
                        "segmentId": "seg-med",
                        "quote": MEDICINE_QUOTE,
                        "quoteStartSeconds": 10.0,
                    }
                ],
            }
        ],
    )
    response = _post_translation(
        api_client, consultation_id, "pcm", correlation_id="corr-translate-existing"
    )
    assert response.status_code == 200, response.text
    assert response.json()["explanation"]["id"] == "exp-existing-pcm"
    assert response.json()["statements"][0]["text"] == "Existing Pidgin statement."
    assert len(language_model.requests) == 0


def test_translate_provider_failure_retries_then_502_and_failed_version(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
    log_buffer: StringIO,
) -> None:
    consultation_id = _seed_source(api_client, session_factory)
    language_model.queue(LanguageModelTimeout())
    language_model.queue({"schemaVersion": "wrong", "statements": []})
    language_model.queue(LanguageModelProviderUnavailable())

    response = _post_translation(
        api_client, consultation_id, "yo", correlation_id="corr-translate-502"
    )
    assert response.status_code == 502, response.text
    assert_error_envelope(response.json(), "corr-translate-502", "bad_gateway")
    assert response.json()["error"].get("retryable") is True
    assert len(language_model.requests) == 3

    failed = load_explanation(session_factory, consultation_id, language="yo")
    assert failed is not None
    assert failed.status == "failed"
    read_failed = api_client.get(
        f"/consultations/{consultation_id}/explanation?language=yo",
        headers=session_headers(),
    )
    assert read_failed.status_code == 409, read_failed.text

    source = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(),
    )
    assert source.status_code == 200, source.text
    assert MEDICINE_QUOTE in [
        statement["text"] for statement in source.json()["statements"]
    ]

    # A retry after failure regenerates instead of returning the failed version.
    language_model.queue(_translation_output("yo"))
    retry = _post_translation(
        api_client, consultation_id, "yo", correlation_id="corr-translate-retry-ok"
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["explanation"]["status"] == "ready"
    assert len(language_model.requests) == 4

    logged = log_buffer.getvalue()
    for secret in (MEDICINE_QUOTE, CONDITION_QUOTE, WARNING_QUOTE, SECRET_QUOTE):
        assert secret not in logged


def test_translate_rejects_changed_dose_and_keeps_source_intact(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id = _seed_source(api_client, session_factory)
    bad_output = _translation_output(
        "ig",
        medicine_text="Were Panadol 250 mg ugtwo ugboolaa fun ubochi 3.",
    )
    for _attempt in range(3):
        language_model.queue(dict(bad_output))

    response = _post_translation(
        api_client, consultation_id, "ig", correlation_id="corr-translate-dose"
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"].get("retryable") is True
    assert len(language_model.requests) == 3
    failed = load_explanation(session_factory, consultation_id, language="ig")
    assert failed is not None
    assert failed.status == "failed"

    source = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(),
    )
    assert source.status_code == 200, source.text
    assert MEDICINE_QUOTE in [
        statement["text"] for statement in source.json()["statements"]
    ]


def test_translate_keeps_mixed_pidgin_quote_verbatim_with_translation(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id = _seed_source(
        api_client,
        session_factory,
        medicine_quote=PIDGIN_QUOTE,
        medicine_quote_language="pcm",
    )
    language_model.queue(
        _translation_output("ha", medicine_quote=PIDGIN_QUOTE)
    )
    response = _post_translation(
        api_client, consultation_id, "ha", correlation_id="corr-translate-pcm-quote"
    )
    assert response.status_code == 200, response.text
    medicine = response.json()["statements"][1]
    pidgin_citation = medicine["citations"][0]
    assert pidgin_citation["quote"] == PIDGIN_QUOTE
    assert pidgin_citation["quoteLanguage"] == "pcm"
    assert pidgin_citation["quoteTranslation"] == (
        "Mu Panadol 500 mg lemeji lojoojumo fun ojo 3."
    )
    assert pidgin_citation["quoteStartSeconds"] == 10.0
    reference_citation = medicine["citations"][1]
    assert reference_citation["quote"] == REFERENCE_QUOTE
    assert reference_citation["quoteTranslation"] == "Fun irora ati iba"


def test_translate_minimal_output_matches_citations_server_side(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    # A minimal model reply may omit statement/citation identifiers and the reference
    # quote translation; the server still copies every identifier from the source.
    consultation_id = _seed_source(api_client, session_factory)
    language_model.queue(
        {
            "statements": [
                {
                    "text": "O ni iko ni ayo.",
                    "citations": [
                        {"quote": CONDITION_QUOTE, "quoteTranslation": "O ni iko ni ayo."}
                    ],
                },
                {
                    "text": "Mu Panadol 500 mg lemeji lojoojumo fun ojo 3.",
                    "citations": [
                        {
                            "quote": MEDICINE_QUOTE,
                            "quoteTranslation": "Mu Panadol 500 mg fun ojo 3.",
                        },
                        {"quote": REFERENCE_QUOTE},
                    ],
                },
                {
                    "text": "Pada wa ti o ba ni iba.",
                    "citations": [
                        {
                            "quote": WARNING_QUOTE,
                            "quoteTranslation": "Pada wa ti o ba ni iba.",
                        }
                    ],
                },
            ]
        }
    )
    response = _post_translation(
        api_client, consultation_id, "yo", correlation_id="corr-translate-minimal"
    )
    assert response.status_code == 200, response.text
    medicine = response.json()["statements"][1]
    assert medicine["citations"][0]["segmentId"] == "seg-med"
    assert medicine["citations"][0]["quote"] == MEDICINE_QUOTE
    assert medicine["citations"][1]["medicineReferenceId"] == "med-paracetamol"
    assert medicine["citations"][1]["referenceField"] == "uses"
    assert medicine["citations"][1]["quote"] == REFERENCE_QUOTE
    assert medicine["citations"][1]["quoteTranslation"] is None


def test_translate_auth_and_lifecycle_gates(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id = _seed_source(api_client, session_factory)

    no_auth = api_client.post(
        f"/consultations/{consultation_id}/explanation/translations",
        headers={"X-Correlation-ID": "corr-translate-no-auth"},
        json={"language": "yo"},
    )
    assert no_auth.status_code == 401, no_auth.text
    assert_error_envelope(no_auth.json(), "corr-translate-no-auth", "unauthorized")

    other_session = api_client.post(
        f"/consultations/{consultation_id}/explanation/translations",
        headers=session_headers(SECOND_SESSION_KEY),
        json={"language": "yo"},
    )
    assert other_session.status_code == 401, other_session.text

    missing_consultation = api_client.post(
        "/consultations/no-such-consultation/explanation/translations",
        headers=session_headers(),
        json={"language": "yo"},
    )
    assert missing_consultation.status_code == 404, missing_consultation.text

    with session_factory() as session:
        consent = (
            session.query(ConsentRecord)
            .filter_by(consultation_id=consultation_id)
            .one()
        )
        consent.revoked_at = NOW
        session.commit()
    revoked = _post_translation(
        api_client, consultation_id, "yo", correlation_id="corr-translate-revoked"
    )
    assert revoked.status_code == 410, revoked.text
    assert_error_envelope(revoked.json(), "corr-translate-revoked", "gone")
    assert len(language_model.requests) == 0
