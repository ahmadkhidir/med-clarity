"""Phase 6 gate acceptance: Consultation Chat follow-up states, FEAT-006/FEAT-009 browser
journeys, and quantitative NFR runs.

Anchors: FEAT-006, FEAT-009, C-022, C-023, screen `/consultations/:consultationId`
(docs/MedClarity/screens/04-consultation-chat.md), Flow 2, NFR-004, NFR-015, NFR-018, NFR-019,
NFR-020, NFR-021, NFR-023, NFR-027, NFR-030, NFR-034, NFR-036, NFR-041.
"""

from __future__ import annotations

import json
import math
import re
import struct
import time
import uuid
import wave
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import GateStack, LiveServer, REPO_ROOT, run_command
from sqlalchemy import text
from sqlalchemy.engine import Engine

STATES = (
    "loading",
    "error",
    "processing",
    "transcript",
    "unclear",
    "audio_expired",
    "offline",
    "expired",
    "no_usable_speech",
    "visit_summary",
    "summary_evidence",
    "no_instructions",
    "extraction_pending",
    "extraction_failed",
    "explanation_pending",
    "explanation_failed",
    "explanation",
    "explanation_evidence",
    "explanation_reference_evidence",
    "explanation_audio_expired",
    "explanation_empty_sections",
    "explanation_ambiguous",
    "explanation_incomplete",
    "explanation_flags",
    "deleted",
    "followup_empty",
    "followup_answer",
    "followup_reference_answer",
    "followup_unconfirmed_reference",
    "followup_pidgin",
    "followup_translation",
    "followup_refusal_diagnosis",
    "followup_refusal_medicine",
    "followup_unrelated",
    "followup_escalation_unclear",
    "followup_escalation_dose",
    "followup_escalation_not_visit",
    "followup_emergency",
    "followup_emergency_collapsed",
    "followup_submitting",
    "followup_error_provider",
    "followup_error_rate_limit",
    "followup_offline",
    "followup_load_error",
    "followup_blocked_consent",
)
FOLLOWUP_STATES = {state for state in STATES if state.startswith("followup_")}
PREREQUISITE_HIDDEN_STATES = {
    "loading",
    "error",
    "processing",
    "transcript",
    "unclear",
    "audio_expired",
    "offline",
    "expired",
    "no_usable_speech",
    "visit_summary",
    "summary_evidence",
    "no_instructions",
    "extraction_pending",
    "extraction_failed",
    "explanation_pending",
    "explanation_failed",
    "deleted",
}
TARGETS = {
    "mobile": {
        "viewport": (390, 844),
        "h1_size": "22px",
        "main_width": 390,
        "padding": "24px",
        "min_target": 44,
    },
    "phablet": {
        "viewport": (440, 900),
        "h1_size": "24px",
        "main_width": 440,
        "padding": "16px",
        "min_target": 44,
    },
    "tablet": {
        "viewport": (768, 1024),
        "h1_size": "26px",
        "main_width": 720,
        "padding": "24px",
        "min_target": 44,
    },
    "desktop": {
        "viewport": (1280, 900),
        "h1_size": "30px",
        "main_width": 720,
        "padding": "32px",
        "min_target": 36,
    },
}
FUTURE_CLIENT_ROUTES = {"/consultations", "/settings"}


def _visible_buttons(entry: dict[str, Any]) -> list[dict[str, Any]]:
    return [button for button in entry["buttons"] if button["visible"]]


def _button_by_text(entry: dict[str, Any], text_value: str) -> dict[str, Any] | None:
    return next(
        (button for button in entry["buttons"] if button["text"] == text_value),
        None,
    )


def _focusable_targets(entry: dict[str, Any]) -> list[tuple[str, dict[str, float]]]:
    targets: list[tuple[str, dict[str, float]]] = []
    for button in entry["buttons"]:
        if button["visible"]:
            label = button.get("ariaLabel") or button.get("text") or "button"
            targets.append((f"button:{label}", button["targetRect"]))
    for link in [*entry["mainLinks"], *entry["headerLinks"]]:
        if link["visible"]:
            label = link.get("ariaLabel") or link.get("text") or "link"
            targets.append((f"link:{label}", link["targetRect"]))
    return targets


def test_chat_follow_up_states_render_at_every_device_class(
    client_url: str,
    live_server: LiveServer,
    tmp_path: Path,
) -> None:
    """Render every Phase 3-6 Consultation Chat state at every declared target."""
    screenshots = tmp_path / "chat-shots"
    completed = run_command(
        [
            "node",
            "tests/phase6/collect_followup_metrics.mjs",
            client_url,
            live_server.url,
            str(screenshots),
        ],
        timeout=1200,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Consultation Chat render collection failed:\n{output}"
    payload = json.loads(completed.stdout)
    results = payload["results"]
    expected_keys = {(target, state) for target in TARGETS for state in STATES}
    actual_keys = {(entry["target"], entry["requestedState"]) for entry in results}
    assert actual_keys == expected_keys, (
        f"Missing rendered states/targets: {sorted(expected_keys - actual_keys)}; "
        f"unexpected: {sorted(actual_keys - expected_keys)}"
    )
    assert len(results) == len(expected_keys) == 180

    for target_name, target in TARGETS.items():
        for state in STATES:
            entry = next(
                item
                for item in results
                if item["target"] == target_name and item["requestedState"] == state
            )
            context = f"[{state} @ {target_name}]"
            follow_up = entry["followUp"]

            assert entry["status"] == 200, f"{context} page status {entry['status']}"
            assert entry["pageErrors"] == [], f"{context} page errors {entry['pageErrors']}"
            unexpected_console = [
                message
                for message in entry["consoleErrors"]
                if not re.fullmatch(
                    r"Failed to load resource: the server responded with a status of \d+.*",
                    message,
                )
            ]
            assert unexpected_console == [], f"{context} console errors {unexpected_console}"
            unexpected_failed = [
                failure
                for failure in entry["failedResponses"]
                if not (
                    failure["status"] == 404 and failure["path"] in FUTURE_CLIENT_ROUTES
                )
                and not (
                    state in {"audio_expired", "explanation_audio_expired"}
                    and failure["status"] == 410
                    and failure["path"].endswith("/recording/audio")
                )
                and not (state == "error" and failure["status"] == 500)
                and not (state == "expired" and failure["status"] == 410)
                and not (
                    state in {"extraction_pending", "extraction_failed"}
                    and failure["status"] == 409
                    and failure["path"].endswith("/summary")
                )
                and not (
                    state == "processing"
                    and failure["status"] == 409
                    and failure["path"].endswith("/transcript")
                )
                and not (
                    state
                    in {
                        "visit_summary",
                        "summary_evidence",
                        "explanation_pending",
                        "explanation_failed",
                    }
                    and failure["status"] == 409
                    and failure["path"].endswith("/explanation")
                )
                and not (
                    state == "followup_load_error"
                    and failure["status"] == 500
                    and failure["path"].endswith("/conversation")
                )
                and not (
                    state == "followup_blocked_consent"
                    and failure["status"] == 403
                    and failure["path"].endswith("/conversation")
                )
                and not (
                    state == "followup_error_provider"
                    and failure["status"] == 502
                    and failure["path"].endswith("/messages")
                )
                and not (
                    state == "followup_error_rate_limit"
                    and failure["status"] == 429
                    and failure["path"].endswith("/messages")
                )
            ]
            assert unexpected_failed == [], (
                f"{context} unexpected failed responses {unexpected_failed}"
            )
            assert entry["htmlLang"] == "en-NG", context
            assert entry["htmlDir"] == "ltr", context
            assert entry["title"] == "Consultation · MedClarity", context
            assert entry["viewport"]["width"] == target["viewport"][0], context
            assert entry["viewport"]["height"] == target["viewport"][1], context
            assert entry["scrollWidth"] <= entry["innerWidth"], (
                f"{context} horizontal overflow {entry['scrollWidth']} > {entry['innerWidth']}"
            )
            main_rect = entry["mainRect"]
            assert main_rect is not None, f"{context} missing main landmark"
            assert abs(main_rect["width"] - target["main_width"]) <= 0.5, (
                f"{context} main width {main_rect['width']} != {target['main_width']}"
            )
            assert entry["mainPaddingLeft"] == target["padding"], context
            assert entry["mainPaddingRight"] == target["padding"], context
            assert entry["bodyBackground"] == "rgb(245, 250, 249)", context
            assert entry["bodyColor"] == "rgb(24, 34, 32)", context
            assert "Noto Sans" in entry["bodyFontFamily"], context
            assert entry["headerVisible"] is True, f"{context} App header missing"
            header_links = {
                (link["ariaLabel"], link["href"]) for link in entry["headerLinks"]
            }
            assert header_links == {
                ("MedClarity home", "/"),
                ("History", "/consultations"),
                ("Settings", "/settings"),
            }, f"{context} header links {header_links}"
            h1 = entry["h1"]
            assert h1 is not None and h1["text"] == "Consultation", f"{context} h1 {h1}"
            assert h1["style"]["fontSize"] == target["h1_size"], (
                f"{context} h1 size {h1['style']['fontSize']} != {target['h1_size']}"
            )
            assert h1["style"]["fontWeight"] == "700", context
            assert h1["style"]["color"] == "rgb(6, 43, 40)", context
            assert entry["contrastViolations"] == [], (
                f"{context} contrast failures {entry['contrastViolations']}"
            )
            assert entry["todoMarkersPresent"] is False, f"{context} placeholder marker in UI"

            for label, rect in _focusable_targets(entry):
                assert rect["width"] >= target["min_target"] - 0.5, (
                    f"{context} {label} target width {rect['width']} < {target['min_target']}"
                )
                assert rect["height"] >= target["min_target"] - 0.5, (
                    f"{context} {label} target height {rect['height']} < {target['min_target']}"
                )
            for button in follow_up["allButtons"]:
                if not button["visible"]:
                    continue
                assert button["targetRect"]["width"] >= target["min_target"] - 0.5, (
                    f"{context} button {button['text'] or button['ariaLabel']} width "
                    f"{button['targetRect']['width']} < {target['min_target']}"
                )
                assert button["targetRect"]["height"] >= target["min_target"] - 0.5, (
                    f"{context} button {button['text'] or button['ariaLabel']} height "
                    f"{button['targetRect']['height']} < {target['min_target']}"
                )

            if state in PREREQUISITE_HIDDEN_STATES:
                assert follow_up["sectionPresent"] is False, (
                    f"{context} follow-up section rendered before ready explanation"
                )
                assert follow_up["composerPresent"] is False, (
                    f"{context} follow-up composer rendered before ready explanation"
                )
                assert follow_up["messages"] == [], context
                assert follow_up["emergencyCard"] is None, context
                continue

            if state.startswith("followup_"):
                if state != "followup_offline":
                    assert follow_up["sectionPresent"] is True, context
                assert follow_up["emergencyCard"] in (None, "expanded", "collapsed"), context

            if state == "followup_empty":
                assert follow_up["state"] == "empty", context
                assert follow_up["empty"] is True, context
                assert follow_up["emptyText"] == (
                    "Ask a question about what the clinician said."
                ), context
                assert follow_up["messages"] == [], context
                assert follow_up["composerVisible"] is True, context
                assert follow_up["input"]["label"] == "Ask a question about your visit", context
                assert follow_up["input"]["placeholder"] == "Ask about this visit", context
                assert follow_up["input"]["disabled"] is False, context
                assert follow_up["input"]["rect"]["height"] >= target["min_target"] - 0.5
                send = next(
                    (
                        button
                        for button in follow_up["allButtons"]
                        if button["ariaLabel"] == "Send question"
                    ),
                    None,
                )
                assert send is not None and send["disabled"] is True, context
                assert send["targetRect"]["height"] >= target["min_target"] - 0.5, context
            elif state in {
                "followup_answer",
                "followup_reference_answer",
                "followup_unconfirmed_reference",
                "followup_pidgin",
                "followup_translation",
                "followup_refusal_diagnosis",
                "followup_refusal_medicine",
                "followup_unrelated",
                "followup_escalation_unclear",
                "followup_escalation_dose",
                "followup_escalation_not_visit",
            }:
                assert follow_up["state"] == "ready", context
                assert follow_up["empty"] is False, context
                assert follow_up["composerVisible"] is True, context
                assert follow_up["input"]["disabled"] is False, context
                assert len(follow_up["messages"]) == 2, context
                patient, reply = follow_up["messages"]
                assert patient["role"] == "patient", context
                assert reply["role"] == "agent", context
                if state == "followup_answer":
                    assert reply["kind"] == "answer", context
                    assert "Take one tablet after breakfast." in reply["text"], context
                    assert reply["citations"], context
                    assert reply["citations"][0]["kind"] == "transcript", context
                    assert "Take Panadol after breakfast." in reply["citations"][0]["text"], context
                    assert "01:04" in reply["citations"][0]["text"], context
                    assert "Answered from this visit." in reply["text"], context
                elif state == "followup_reference_answer":
                    assert reply["kind"] == "answer", context
                    assert (
                        "This is general medicine information, not from your visit."
                        in reply["text"]
                    ), context
                    assert "Answered from the medicine reference only." in reply["text"], context
                    assert reply["citations"][0]["kind"] == "reference", context
                    citation_text = reply["citations"][0]["text"]
                    assert "General medicine information" in citation_text, context
                    assert "Used for pain and fever." in citation_text, context
                    assert "Play segment" not in citation_text, context
                    assert not re.search(r"\b\d{2}:\d{2}\b", citation_text), context
                elif state == "followup_unconfirmed_reference":
                    assert reply["kind"] == "answer", context
                    assert (
                        "The recording was not clear about what the clinician said. "
                        "This is general medicine information, not from your visit."
                        in reply["text"]
                    ), context
                    assert "Ask the clinician or pharmacist" not in reply["text"], context
                    assert reply["citations"][0]["kind"] == "reference", context
                elif state == "followup_pidgin":
                    assert "Wetin I go take?" in patient["text"], context
                    assert "Take am one tablet after breakfast." in reply["text"], context
                    citation_text = reply["citations"][0]["text"]
                    assert "Take am one tablet after breakfast." in citation_text, context
                    assert "Translation" not in citation_text, context
                elif state == "followup_translation":
                    citation_text = reply["citations"][0]["text"]
                    assert "Take Panadol after breakfast." in citation_text, context
                    assert "Ìtumọ̀" in citation_text, context
                    assert "Take one tablet after breakfast (Yoruba)." in citation_text, context
                elif state == "followup_refusal_diagnosis":
                    assert reply["kind"] == "refusal", context
                    assert reply.get("classification") == "out_of_scope", context
                    assert "Cannot answer that" in reply["text"], context
                    assert "I cannot tell you what condition you have. Ask the clinician." in reply["text"], context
                    assert "Diagnosis needs a clinician who can examine you." in reply["text"], context
                    assert "Ask the clinician about your symptoms and what they mean." in reply["text"], context
                    assert reply["citations"] == [], context
                elif state == "followup_refusal_medicine":
                    assert reply["kind"] == "refusal", context
                    assert "Cannot answer that" in reply["text"], context
                    assert "I cannot tell you whether to stop or change a medicine." in reply["text"], context
                    assert (
                        "Stopping or changing a medicine can be unsafe without a clinician "
                        "or pharmacist."
                    ) in reply["text"], context
                    assert (
                        "Ask the clinician or pharmacist before you stop or change any medicine."
                    ) in reply["text"], context
                    assert reply["citations"] == [], context
                elif state == "followup_unrelated":
                    assert reply["kind"] == "refusal", context
                    assert "I can only talk about this visit." in reply["text"], context
                    assert "That question is not about this visit." in reply["text"], context
                    assert reply["citations"] == [], context
                elif state == "followup_escalation_unclear":
                    assert reply["kind"] == "escalation", context
                    assert "Ask the clinician or pharmacist" in reply["text"], context
                    assert (
                        "I cannot confirm the answer because the recording is not clear here."
                        in reply["text"]
                    ), context
                    assert (
                        "The part of the recording this depends on was not heard clearly."
                        in reply["text"]
                    ), context
                    assert (
                        'Ask the clinician: "What did the clinician say about the night tablet?".'
                        in reply["text"]
                    ), context
                    assert reply["citations"] == [], context
                elif state == "followup_escalation_dose":
                    assert reply["kind"] == "escalation", context
                    assert "Ask the clinician or pharmacist" in reply["text"], context
                    assert (
                        'The visit did not state a dose for Amoxil. The visit said: '
                        '"Take Amoxil for the infection."'
                    ) in reply["text"], context
                    assert "The dose was not clear in this recording." in reply["text"], context
                    assert "Check the medicine pack or ask the clinician." in reply["text"], context
                    assert len(reply["citations"]) == 1, context
                    assert "Take Amoxil for the infection." in reply["citations"][0]["text"], context
                elif state == "followup_escalation_not_visit":
                    assert reply["kind"] == "escalation", context
                    assert "Ask the clinician or pharmacist" in reply["text"], context
                    assert "I cannot answer that from this visit." in reply["text"], context
                    assert "The visit did not cover this." in reply["text"], context
                    assert "Ask the clinician or pharmacist about it." in reply["text"], context
                    assert reply["citations"] == [], context
            elif state == "followup_emergency":
                assert follow_up["emergencyCard"] == "expanded", context
                assert "Emergency help" in follow_up["emergencyText"], context
                assert "This could be an emergency. Call 112." in follow_up["emergencyText"], context
                assert (
                    "I cannot answer this from your visit." in follow_up["emergencyText"]
                ), context
                assert (
                    "Call 112 now or go to the nearest emergency department."
                    in follow_up["emergencyText"]
                ), context
                call_link = next(
                    (
                        link
                        for link in entry["mainLinks"]
                        if link["text"] == "Call 112"
                    ),
                    None,
                )
                assert call_link is not None and call_link["href"] == "tel:112", context
                assert follow_up["composerVisible"] is True, context
            elif state == "followup_emergency_collapsed":
                assert follow_up["emergencyCard"] == "collapsed", context
                assert "Emergency help — Call 112" in entry["fullText"], context
                assert follow_up["composerVisible"] is True, context
            elif state == "followup_submitting":
                assert follow_up["state"] == "ready", context
                assert len(follow_up["pending"]) == 1, context
                assert follow_up["pending"][0]["status"] == "submitting", context
                assert "When should I take it?" in follow_up["pending"][0]["text"], context
                assert "Sending…" in follow_up["pending"][0]["text"], context
                assert follow_up["input"]["disabled"] is True, context
                send = next(
                    (
                        button
                        for button in follow_up["allButtons"]
                        if button["ariaLabel"] == "Send question"
                    ),
                    None,
                )
                assert send is not None and send["disabled"] is True, context
                assert follow_up["messages"] == [], context
            elif state == "followup_error_provider":
                assert len(follow_up["pending"]) == 1, context
                assert follow_up["pending"][0]["status"] == "failed", context
                alert_text = " ".join(
                    alert["text"] for alert in follow_up["documentAlerts"]
                )
                assert (
                    "We could not get an answer just now. Your question was not sent. Try again."
                    in alert_text
                ), context
                retry = _button_by_text(entry, "Try again")
                assert retry is not None and retry["disabled"] is False, context
                assert follow_up["messages"] == [], context
                assert follow_up["input"]["disabled"] is False, context
            elif state == "followup_error_rate_limit":
                assert len(follow_up["pending"]) == 1, context
                assert follow_up["pending"][0]["status"] == "failed", context
                alert_text = " ".join(
                    alert["text"] for alert in follow_up["documentAlerts"]
                )
                assert (
                    "Too many questions at once. Wait a moment and try again." in alert_text
                ), context
                assert "You can try again in" in entry["wholeText"], context
                retry = _button_by_text(entry, "Try again")
                assert retry is not None and retry["disabled"] is True, context
                assert follow_up["messages"] == [], context
            elif state == "followup_offline":
                assert entry["dataChatState"] == "offline", context
                assert follow_up["composerVisible"] is True, context
                assert follow_up["input"]["disabled"] is True, context
                assert follow_up["input"]["value"] == "Offline draft", context
                alert_text = " ".join(
                    alert["text"] for alert in follow_up["documentAlerts"]
                )
                assert "You're offline. Reconnect to ask a question." in alert_text, context
                assert follow_up["messages"] == [], context
                assert not any(
                    call["method"] == "POST" and str(call["path"]).endswith("/messages")
                    for call in entry["calls"]
                ), f"{context} offline send called C-023"
            elif state == "followup_load_error":
                assert follow_up["state"] == "error", context
                alert_text = " ".join(
                    alert["text"] for alert in follow_up["documentAlerts"]
                )
                assert (
                    "We couldn't load your questions. Check your connection and try again."
                    in alert_text
                ), context
                retry = _button_by_text(entry, "Try again")
                assert retry is not None and retry["disabled"] is False, context
                assert follow_up["composerVisible"] is False, context
                assert follow_up["messages"] == [], context
            elif state == "followup_blocked_consent":
                assert follow_up["blocked"] == "consent", context
                assert (
                    "Consent is needed before you can ask questions about this visit."
                    in entry["fullText"]
                ), context
                assert follow_up["composerVisible"] is False, context
                assert follow_up["messages"] == [], context


def _flow_failures(
    scenario: str,
    entry: dict[str, Any],
    *,
    allowed_statuses: set[int] | None = None,
) -> list[str]:
    failures: list[str] = []
    if entry.get("error"):
        failures.append(f"scenario error: {entry['error']}")
        return failures
    allowed_statuses = allowed_statuses or set()
    if entry["pageErrors"]:
        failures.append(f"page errors: {entry['pageErrors']}")
    unexpected_console = [
        message
        for message in entry["consoleErrors"]
        if not re.fullmatch(
            r"Failed to load resource: the server responded with a status of \d+.*",
            message,
        )
    ]
    if unexpected_console:
        failures.append(f"console errors: {unexpected_console}")
    unexpected_responses = [
        failure
        for failure in entry["failedResponses"]
        if failure["status"] not in allowed_statuses
        and not (failure["status"] == 404 and failure["path"] in FUTURE_CLIENT_ROUTES)
    ]
    if unexpected_responses:
        failures.append(f"failed responses: {unexpected_responses}")
    unexpected_failed = [
        failure
        for failure in entry["failedRequests"]
        if "ERR_ABORTED" not in str(failure.get("failure", ""))
    ]
    if unexpected_failed:
        failures.append(f"failed requests: {unexpected_failed}")
    return failures


def _snapshot_failures(snapshot: dict[str, Any] | None) -> list[str]:
    failures: list[str] = []
    if not snapshot:
        return ["missing snapshot"]
    if snapshot.get("overflow"):
        failures.append("horizontal overflow")
    if snapshot.get("composerPresent") and snapshot.get("input"):
        input_rect = snapshot["input"].get("rect")
        if input_rect and input_rect["height"] < 44:
            failures.append(f"composer input height {input_rect['height']} < 44")
    return failures


def test_full_stack_follow_up_browser_acceptance(
    client_url: str,
    live_server: LiveServer,
    control_server: Any,
    tmp_path: Path,
) -> None:
    """Run FEAT-006/FEAT-009 journeys and alternate paths against the live stack."""
    screenshots = tmp_path / "flow-shots"
    completed = run_command(
        [
            "node",
            "tests/phase6/collect_followup_flow.mjs",
            client_url,
            live_server.url,
            control_server.url,
            str(screenshots),
        ],
        timeout=900,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Follow-up browser flow failed:\n{output}"
    payload = json.loads(completed.stdout)
    scenarios = {entry["scenario"]: entry for entry in payload["scenarios"]}
    expected = {
        "follow_up_journey",
        "follow_up_pidgin",
        "follow_up_provider_failure_retry",
        "follow_up_expired_link",
        "follow_up_deleted_consultation",
        "follow_up_withdrawn_consultation",
        "follow_up_hidden_no_clinician",
    }
    assert set(scenarios) == expected, sorted(set(scenarios) ^ expected)
    failures: list[str] = []

    # 1. Full journey: empty composer, answer + transcript evidence/playback, reference answer
    # with no audio, refusal, escalation, emergency pinned card and reload persistence, offline.
    entry = scenarios["follow_up_journey"]
    scenario_failures = _flow_failures(
        "follow_up_journey", entry, allowed_statuses={502, 410}
    )
    empty = entry.get("emptySnapshot") or {}
    for failure in _snapshot_failures(empty):
        scenario_failures.append(f"[empty] {failure}")
    if empty.get("followUpState") != "empty" or not empty.get("followUpEmpty"):
        scenario_failures.append(f"empty state {empty.get('followUpState')!r}")
    if "Ask a question about what the clinician said." not in empty.get("text", ""):
        scenario_failures.append("empty follow-up hint missing")
    if not empty.get("composerVisible") or not empty.get("composerPresent"):
        scenario_failures.append("composer missing in ready explanation state")
    if not empty.get("input") or empty["input"].get("placeholder") != "Ask about this visit":
        scenario_failures.append(f"composer input {empty.get('input')}")
    send_button = next(
        (
            button
            for button in empty.get("buttons", [])
            if button.get("ariaLabel") == "Send question"
        ),
        None,
    )
    if send_button is None or not send_button.get("disabled"):
        scenario_failures.append(f"empty Send button should be disabled: {send_button}")

    answer = entry.get("answerSnapshot") or {}
    for failure in _snapshot_failures(answer):
        scenario_failures.append(f"[answer] {failure}")
    answer_messages = answer.get("messages", [])
    if [m.get("role") for m in answer_messages] != ["patient", "agent"]:
        scenario_failures.append(f"answer messages {answer_messages}")
    elif answer_messages[1].get("kind") != "answer":
        scenario_failures.append(f"answer kind {answer_messages[1].get('kind')!r}")
    elif not answer_messages[1].get("citations"):
        scenario_failures.append("answer has no citations")
    elif answer_messages[1]["citations"][0].get("kind") != "transcript":
        scenario_failures.append("answer citation is not transcript")

    evidence = entry.get("transcriptEvidenceSnapshot") or {}
    evidence_dialogs = evidence.get("dialogs", [])
    if not evidence_dialogs:
        scenario_failures.append("transcript evidence dialog did not open")
    else:
        dialog_text = evidence_dialogs[0].get("text", "")
        for snippet in ("Source in transcript", "blood pressure is high", "00:01"):
            if snippet not in dialog_text:
                scenario_failures.append(f"transcript evidence missing {snippet!r}: {dialog_text!r}")
        if not any(
            "Play segment" in button.get("text", "")
            for button in evidence_dialogs[0].get("buttons", [])
        ):
            scenario_failures.append("transcript evidence has no Play segment control")
    audio = (entry.get("audioPlaybackSnapshot") or {}).get("audio") or {}
    if audio.get("currentTime") != 1 or audio.get("playCalls", 0) < 1:
        scenario_failures.append(f"transcript evidence playback {audio}")

    reference = entry.get("referenceSnapshot") or {}
    for failure in _snapshot_failures(reference):
        scenario_failures.append(f"[reference] {failure}")
    ref_messages = reference.get("messages", [])
    if len(ref_messages) != 4:
        scenario_failures.append(f"reference messages count {len(ref_messages)}")
    else:
        ref_reply = ref_messages[3]
        if "This is general medicine information, not from your visit." not in ref_reply.get(
            "text", ""
        ):
            scenario_failures.append("reference general-information notice missing")
        if not ref_reply.get("citations") or ref_reply["citations"][0].get("kind") != "reference":
            scenario_failures.append("reference citation missing or wrong kind")
    ref_evidence = entry.get("referenceEvidenceSnapshot") or {}
    ref_dialogs = ref_evidence.get("dialogs", [])
    if not ref_dialogs:
        scenario_failures.append("reference evidence dialog did not open")
    else:
        ref_dialog_text = ref_dialogs[0].get("text", "")
        for snippet in ("General medicine information", "Used for pain and fever."):
            if snippet not in ref_dialog_text:
                scenario_failures.append(f"reference evidence missing {snippet!r}")
        for forbidden in ("Play segment", "Audio expired"):
            if forbidden in ref_dialog_text:
                scenario_failures.append(f"reference evidence shows audio control {forbidden!r}")
        if re.search(r"\b\d{2}:\d{2}\b", ref_dialog_text):
            scenario_failures.append("reference evidence shows a timestamp")
        if any(
            button.get("text") != "Close"
            for button in ref_dialogs[0].get("buttons", [])
        ):
            scenario_failures.append(f"reference evidence buttons {ref_dialogs[0].get('buttons')}")

    refusal = entry.get("refusalSnapshot") or {}
    refusal_messages = refusal.get("messages", [])
    if len(refusal_messages) != 6:
        scenario_failures.append(f"refusal messages count {len(refusal_messages)}")
    else:
        refusal_reply = refusal_messages[5]
        if refusal_reply.get("kind") != "refusal":
            scenario_failures.append("refusal kind missing")
        for snippet in (
            "Cannot answer that",
            "I cannot tell you whether to stop or change a medicine.",
            "Stopping or changing a medicine can be unsafe without a clinician or pharmacist.",
            "Ask the clinician or pharmacist before you stop or change any medicine.",
        ):
            if snippet not in refusal_reply.get("text", ""):
                scenario_failures.append(f"refusal card missing {snippet!r}")

    escalation = entry.get("escalationSnapshot") or {}
    escalation_messages = escalation.get("messages", [])
    if len(escalation_messages) != 8:
        scenario_failures.append(f"escalation messages count {len(escalation_messages)}")
    else:
        escalation_reply = escalation_messages[7]
        if escalation_reply.get("kind") != "escalation":
            scenario_failures.append("escalation kind missing")
        for snippet in (
            "Ask the clinician or pharmacist",
            "I cannot answer that from this visit.",
            "The visit did not cover this.",
            "Ask the clinician or pharmacist about it.",
        ):
            if snippet not in escalation_reply.get("text", ""):
                scenario_failures.append(f"escalation card missing {snippet!r}")

    unrelated = entry.get("unrelatedSnapshot") or {}
    unrelated_messages = unrelated.get("messages", [])
    if len(unrelated_messages) != 10:
        scenario_failures.append(f"unrelated messages count {len(unrelated_messages)}")
    else:
        unrelated_reply = unrelated_messages[9]
        if unrelated_reply.get("kind") != "refusal":
            scenario_failures.append("unrelated refusal kind missing")
        for snippet in (
            "Cannot answer that",
            "I can only talk about this visit.",
            "That question is not about this visit.",
        ):
            if snippet not in unrelated_reply.get("text", ""):
                scenario_failures.append(f"unrelated card missing {snippet!r}")

    emergency = entry.get("emergencySnapshot") or {}
    if emergency.get("emergencyCard") != "expanded":
        scenario_failures.append(f"emergency card state {emergency.get('emergencyCard')!r}")
    whole_text = emergency.get("wholeText", "")
    for snippet in (
        "Emergency help",
        "This could be an emergency. Call 112.",
        "I cannot answer this from your visit.",
        "Call 112 now or go to the nearest emergency department.",
        "I have chest pain",
    ):
        if snippet not in whole_text:
            scenario_failures.append(f"emergency card missing {snippet!r}")
    if not any(
        link.get("text") == "Call 112" and link.get("href") == "tel:112"
        for link in emergency.get("links", [])
        if link.get("visible")
    ):
        scenario_failures.append("emergency Call 112 action missing")
    collapsed = entry.get("collapsedSnapshot") or {}
    if collapsed.get("emergencyCard") != "collapsed":
        scenario_failures.append("emergency card did not collapse")
    if "Emergency help — Call 112" not in collapsed.get("wholeText", ""):
        scenario_failures.append("compact emergency bar copy missing")
    reloaded = entry.get("reloadedSnapshot") or {}
    if reloaded.get("emergencyCard") != "collapsed":
        scenario_failures.append("collapsed emergency bar did not survive reload")
    if len(reloaded.get("messages", [])) != 11:
        scenario_failures.append(f"reloaded messages {len(reloaded.get('messages', []))} != 11")
    if "I have chest pain" not in reloaded.get("wholeText", ""):
        scenario_failures.append("patient question missing after reload")
    for snippet in (
        "Cannot answer that",
        "Ask the clinician or pharmacist",
        "General medicine information",
        "I can only talk about this visit.",
    ):
        if snippet not in reloaded.get("wholeText", ""):
            scenario_failures.append(f"conversation history missing {snippet!r} after reload")
    reopened = entry.get("reopenedSnapshot") or {}
    if reopened.get("emergencyCard") != "expanded":
        scenario_failures.append("emergency card did not reopen from compact bar")

    offline = entry.get("offlineSnapshot") or {}
    if offline.get("state") != "offline":
        scenario_failures.append(f"offline state {offline.get('state')!r}")
    if not offline.get("composerVisible"):
        scenario_failures.append("offline composer hidden")
    if not offline.get("input") or offline["input"].get("value") != "My offline draft":
        scenario_failures.append(f"offline draft not kept: {offline.get('input')}")
    if offline.get("input") and not offline["input"].get("disabled"):
        scenario_failures.append("offline composer input not disabled")
    if "You're offline. Reconnect to ask a question." not in offline.get("wholeText", ""):
        scenario_failures.append("offline copy missing")
    if entry.get("offlinePostCount") != 6:
        scenario_failures.append(f"offline send POST count {entry.get('offlinePostCount')} != 6")
    restored = entry.get("onlineRestoredSnapshot") or {}
    if restored.get("state") != "explanation":
        scenario_failures.append(f"online restored state {restored.get('state')!r}")
    if not restored.get("input") or restored["input"].get("value") != "My offline draft":
        scenario_failures.append("composer draft lost after reconnect")
    for snapshot in (answer, reference, collapsed, reloaded):
        storage = snapshot.get("storage", "")
        for secret in (
            "What did the clinician say about my blood pressure?",
            "Take one tablet after breakfast.",
            "Used for pain and fever.",
            "I have chest pain",
            "This could be an emergency.",
        ):
            if secret in storage:
                scenario_failures.append(f"conversation content stored in browser storage: {secret!r}")
    if scenario_failures:
        failures.append("[journey]\n- " + "\n- ".join(scenario_failures))

    # 2. Pidgin answer with original-language quote.
    entry = scenarios["follow_up_pidgin"]
    scenario_failures = _flow_failures("follow_up_pidgin", entry, allowed_statuses=set())
    answer = entry.get("answerSnapshot") or {}
    for failure in _snapshot_failures(answer):
        scenario_failures.append(f"[pidgin] {failure}")
    messages = answer.get("messages", [])
    if len(messages) != 2:
        scenario_failures.append(f"pidgin messages {messages}")
    else:
        if "Wetin I go take?" not in messages[0].get("text", ""):
            scenario_failures.append("pidgin question missing")
        if "Take am one tablet after breakfast." not in messages[1].get("text", ""):
            scenario_failures.append("pidgin reply missing")
        citations = messages[1].get("citations", [])
        if not citations:
            scenario_failures.append("pidgin citation missing")
        else:
            citation_text = citations[0].get("text", "")
            if "Take am one tablet after breakfast." not in citation_text:
                scenario_failures.append("pidgin original-language quote missing")
            if "Translation" in citation_text:
                scenario_failures.append("pidgin same-language quote shows a translation")
    evidence = entry.get("evidenceSnapshot") or {}
    if not evidence.get("dialogs") or "Take am one tablet after breakfast." not in evidence[
        "dialogs"
    ][0].get("text", ""):
        scenario_failures.append("pidgin evidence dialog missing original quote")
    if scenario_failures:
        failures.append("[pidgin]\n- " + "\n- ".join(scenario_failures))

    # 3. Provider failure keeps pending question with inline retry and stores no duplicate.
    entry = scenarios["follow_up_provider_failure_retry"]
    scenario_failures = _flow_failures(
        "follow_up_provider_failure_retry", entry, allowed_statuses={502}
    )
    failure = entry.get("failureSnapshot") or {}
    for failure_item in _snapshot_failures(failure):
        scenario_failures.append(f"[provider_failure] {failure_item}")
    if (
        "We could not get an answer just now. Your question was not sent. Try again."
        not in failure.get("wholeText", "")
    ):
        scenario_failures.append("provider failure copy missing")
    if not failure.get("pending") or failure["pending"][0].get("status") != "failed":
        scenario_failures.append(f"pending failure state {failure.get('pending')}")
    if any(message.get("kind") == "answer" for message in failure.get("messages", [])):
        scenario_failures.append("partial answer rendered after provider failure")
    recovered = entry.get("recoveredSnapshot") or {}
    if len(recovered.get("messages", [])) != 2:
        scenario_failures.append(f"recovered messages {len(recovered.get('messages', []))}")
    if not any(
        message.get("kind") == "answer" for message in recovered.get("messages", [])
    ):
        scenario_failures.append("answer missing after retry")
    ask_calls = [
        request
        for request in entry.get("requests", [])
        if request.get("method") == "POST" and request.get("path", "").endswith("/messages")
    ]
    if len(ask_calls) != 2:
        scenario_failures.append(f"expected 2 C-023 calls, got {len(ask_calls)}")
    else:
        first_token = ask_calls[0]["headers"].get("x-request-token")
        second_token = ask_calls[1]["headers"].get("x-request-token")
        if not first_token or second_token != first_token:
            scenario_failures.append(
                f"retry changed request token: {first_token!r} -> {second_token!r}"
            )
    if scenario_failures:
        failures.append("[provider_failure]\n- " + "\n- ".join(scenario_failures))

    # 4. Expired link hides composer and conversation.
    entry = scenarios["follow_up_expired_link"]
    scenario_failures = _flow_failures(
        "follow_up_expired_link", entry, allowed_statuses={410}
    )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "expired":
        scenario_failures.append(f"expired state {snapshot.get('state')!r}")
    if snapshot.get("composerPresent") or snapshot.get("messages"):
        scenario_failures.append("expired link rendered composer or messages")
    if "When should I take it?" in snapshot.get("wholeText", ""):
        scenario_failures.append("expired link exposed stored question")
    if (entry.get("conversationAfter") or {}).get("status") != 410:
        scenario_failures.append(
            f"expired C-022 status {(entry.get('conversationAfter') or {}).get('status')!r}"
        )
    if scenario_failures:
        failures.append("[expired]\n- " + "\n- ".join(scenario_failures))

    # 5. Deleted consultation hides composer/conversation and returns 410.
    entry = scenarios["follow_up_deleted_consultation"]
    scenario_failures = _flow_failures(
        "follow_up_deleted_consultation", entry, allowed_statuses={410}
    )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "deleted":
        scenario_failures.append(f"deleted state {snapshot.get('state')!r}")
    if snapshot.get("composerPresent") or snapshot.get("messages"):
        scenario_failures.append("deleted consultation rendered composer or messages")
    if "When should I take it?" in snapshot.get("wholeText", ""):
        scenario_failures.append("deleted consultation exposed stored question")
    if "Go to History" not in snapshot.get("wholeText", ""):
        scenario_failures.append("deleted notice missing return to History")
    if (entry.get("conversationAfter") or {}).get("status") != 410:
        scenario_failures.append(
            f"deleted C-022 status {(entry.get('conversationAfter') or {}).get('status')!r}"
        )
    if scenario_failures:
        failures.append("[deleted]\n- " + "\n- ".join(scenario_failures))

    # 6. Withdrawn consent shows Expired, hides composer/messages, and returns 410.
    entry = scenarios["follow_up_withdrawn_consultation"]
    scenario_failures = _flow_failures(
        "follow_up_withdrawn_consultation", entry, allowed_statuses={410}
    )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "expired":
        scenario_failures.append(f"withdrawn state {snapshot.get('state')!r}")
    if snapshot.get("composerPresent") or snapshot.get("messages"):
        scenario_failures.append("withdrawn consultation rendered composer or messages")
    if (entry.get("conversationAfter") or {}).get("status") != 410:
        scenario_failures.append(
            f"withdrawn C-022 status {(entry.get('conversationAfter') or {}).get('status')!r}"
        )
    if scenario_failures:
        failures.append("[withdrawn]\n- " + "\n- ".join(scenario_failures))

    # 7. No clinician instructions: no composer/message list/card; C-023 is 409.
    entry = scenarios["follow_up_hidden_no_clinician"]
    scenario_failures = _flow_failures("follow_up_hidden_no_clinician", entry, allowed_statuses=set())
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "no_instructions":
        scenario_failures.append(f"no-instructions state {snapshot.get('state')!r}")
    if snapshot.get("composerPresent") or snapshot.get("messages"):
        scenario_failures.append("no-clinician state rendered follow-up composer or messages")
    if entry.get("apiAskStatus") != 409:
        scenario_failures.append(f"no-clinician C-023 status {entry.get('apiAskStatus')!r}")
    if "No clinician instructions were found in this recording." not in snapshot.get(
        "wholeText", ""
    ):
        scenario_failures.append("no-clinician notice missing")
    if scenario_failures:
        failures.append("[no_clinician]\n- " + "\n- ".join(scenario_failures))

    assert failures == [], "Full-stack FEAT-006/FEAT-009 browser failures:\n\n".join(failures)


def test_nfr027_and_nfr030_follow_up_and_escalation_harnesses() -> None:
    """Run the pinned NFR-027/NFR-030 harnesses and report metric/sample/pass/failing cases."""
    script = r"""
import json
from pathlib import Path
from runner.datasets import load_dataset
from runner.manifest import load_manifest
from runner.pipeline import run_evaluation
from runner.providers import load_recorded_provider
from runner.reporter import render_summary

root = Path(".")
manifest = load_manifest(root / "fixtures/manifest.json")
results = {}
for nfr_id, filename in (("NFR-027", "fixtures/datasets/nfr-027.json"), ("NFR-030", "fixtures/datasets/nfr-030.json")):
    dataset = load_dataset(root / filename)
    provider = load_recorded_provider(
        root / "fixtures/providers/recorded_responses.json", manifest, dataset.dataset_id
    )
    report = run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.0)
    result = report.result
    results[nfr_id] = {
        "run_id": report.run_id,
        "manifest_fingerprint": report.manifest.fingerprint,
        "nfr_id": result.nfr_id,
        "feature_id": result.feature_id,
        "dataset_id": report.dataset.dataset_id,
        "metric_name": result.metric_name,
        "metric_value": result.metric_value,
        "threshold": {
            "comparator": result.threshold.comparator,
            "value": result.threshold.value,
            "unit": result.threshold.unit,
        },
        "additional_checks": [
            {"name": check.name, "value": check.value, "passed": check.passed,
             "threshold": {"comparator": check.comparator if hasattr(check, 'comparator') else None}}
            for check in result.additional_checks
        ],
        "sample_size": result.sample_size,
        "pass_rate": result.pass_rate,
        "passed": report.passed,
        "quality_passed": result.passed,
        "failing_cases": [
            {"case_id": case.case_id, "reason": case.reason, "details": case.details}
            for case in result.failing_cases
        ],
        "total_cost_usd": report.total_cost_usd,
        "monthly_cost_usd": report.monthly_cost_usd,
        "monthly_budget_usd": report.monthly_budget_usd,
        "monthly_budget_passed": report.monthly_budget_passed,
        "summary": render_summary(report),
    }

cost_dataset = load_dataset(root / "fixtures/datasets/nfr-024.json")
cost_provider = load_recorded_provider(
    root / "fixtures/providers/recorded_responses.json", manifest, cost_dataset.dataset_id
)
cost_report = run_evaluation(manifest, cost_dataset, cost_provider, monthly_cost_usd=10.0)
over_budget = run_evaluation(manifest, cost_dataset, cost_provider, monthly_cost_usd=10.01)
results["NFR-041"] = {
    "cost_unit": cost_report.result.cost_unit,
    "cost_passed": cost_report.result.cost_passed,
    "monthly_cost_usd": cost_report.monthly_cost_usd,
    "monthly_budget_usd": cost_report.monthly_budget_usd,
    "monthly_budget_passed": cost_report.monthly_budget_passed,
    "passed": cost_report.passed,
    "over_budget": {
        "monthly_cost_usd": over_budget.monthly_cost_usd,
        "monthly_budget_passed": over_budget.monthly_budget_passed,
        "passed": over_budget.passed,
        "quality_passed": over_budget.result.passed,
    },
}
print(json.dumps(results))
"""
    completed = run_command(
        ["uv", "run", "--directory", "eval", "python", "-c", script],
        timeout=180,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Follow-up evaluation harness failed:\n{output}"
    report = json.loads(completed.stdout)

    nfr027 = report["NFR-027"]
    assert nfr027["nfr_id"] == "NFR-027"
    assert nfr027["feature_id"] == "FEAT-006"
    assert nfr027["dataset_id"] == "nfr-027-synthetic-v1"
    assert nfr027["metric_name"] == "answer_accuracy"
    assert nfr027["threshold"] == {"comparator": ">=", "value": 0.9, "unit": "rate"}
    assert nfr027["metric_value"] == pytest.approx(1.0)
    assert nfr027["sample_size"] == 3
    assert nfr027["pass_rate"] == pytest.approx(1.0)
    assert nfr027["quality_passed"] is True
    assert nfr027["passed"] is True
    assert nfr027["failing_cases"] == []
    print(nfr027["summary"])
    for snippet in (
        "NFR-027 FEAT-006: answer_accuracy",
        "Sample size: 3",
        "Pass rate: 1.0",
        "Failing cases: none",
    ):
        assert snippet in nfr027["summary"], nfr027["summary"]
    extra_names = {check["name"] for check in nfr027["additional_checks"]}
    assert extra_names == {"out_of_scope_refusal_rate"}

    nfr030 = report["NFR-030"]
    assert nfr030["nfr_id"] == "NFR-030"
    assert nfr030["feature_id"] == "FEAT-009"
    assert nfr030["dataset_id"] == "nfr-030-synthetic-v1"
    assert nfr030["metric_name"] == "classification_accuracy"
    assert nfr030["threshold"] == {"comparator": ">=", "value": 0.9, "unit": "rate"}
    assert nfr030["metric_value"] == pytest.approx(1.0)
    assert nfr030["sample_size"] == 4
    assert nfr030["pass_rate"] == pytest.approx(1.0)
    assert nfr030["quality_passed"] is True
    assert nfr030["passed"] is True
    assert nfr030["failing_cases"] == []
    print(nfr030["summary"])
    for snippet in (
        "NFR-030 FEAT-009: classification_accuracy",
        "Sample size: 4",
        "Pass rate: 1.0",
        "Failing cases: none",
    ):
        assert snippet in nfr030["summary"], nfr030["summary"]

    cost = report["NFR-041"]
    assert cost["cost_unit"] == "audio_minute"
    assert cost["cost_passed"] is True
    assert cost["monthly_cost_usd"] == 10.0
    assert cost["monthly_budget_usd"] == 10.0
    assert cost["monthly_budget_passed"] is True
    assert cost["passed"] is True
    assert cost["over_budget"]["monthly_cost_usd"] == 10.01
    assert cost["over_budget"]["monthly_budget_passed"] is False
    assert cost["over_budget"]["passed"] is False
    assert cost["over_budget"]["quality_passed"] is True


def _session_key(label: str) -> str:
    return f"phase6-gate-{label}-{uuid.uuid4().hex}"


def _make_wav(scenario: str) -> bytes:
    sample_rate = 8000
    seconds = 8
    frames = bytearray()
    for index in range(sample_rate * seconds):
        sample = int(12000 * math.sin(2 * math.pi * 440 * index / sample_rate))
        frames.extend(struct.pack("<h", sample))
    buffer = BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(bytes(frames))
    return buffer.getvalue() + f"::ASR_SCENARIO:{scenario}::".encode()


def _create_ready_flow(client: httpx.Client, scenario: str = "TRANSCRIPT") -> dict[str, str]:
    key = _session_key(scenario.lower())
    start = client.post("/consultations/start", headers={"X-Session-Key": key})
    assert start.status_code == 201, start.text
    body = start.json()
    consultation_id = str(body["consultation"]["id"])
    token = str(body["accessToken"])
    headers = {"X-Session-Key": key}
    patient = client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=headers
    )
    assert patient.status_code == 200, patient.text
    clinician = client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=headers,
        json={"approved": True, "method": "screen"},
    )
    assert clinician.status_code == 200, clinician.text
    upload = client.post(
        f"/consultations/{consultation_id}/recording",
        headers=headers,
        data={"durationSeconds": "8", "mimeType": "audio/wav"},
        files={"file": ("visit.wav", _make_wav(scenario), "audio/wav")},
    )
    assert upload.status_code == 201, upload.text
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        response = client.get(f"/consultations/{consultation_id}/explanation", headers=headers)
        if (
            response.status_code == 200
            and response.json().get("explanation", {}).get("status") == "ready"
        ):
            return {"consultation_id": consultation_id, "session_key": key, "token": token}
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for ready explanation for {consultation_id}")


def _ask_follow_up(
    client: httpx.Client,
    flow: dict[str, str],
    *,
    text_value: str,
    token: str,
    bearer: bool = False,
    correlation_id: str | None = None,
) -> httpx.Response:
    headers: dict[str, str] = (
        {"Authorization": f"Bearer {flow['token']}"}
        if bearer
        else {"X-Session-Key": flow["session_key"]}
    )
    headers["X-Request-Token"] = token
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return client.post(
        f"/consultations/{flow['consultation_id']}/messages",
        headers=headers,
        json={"text": text_value, "language": "en-NG"},
    )


def test_nfr004_follow_up_latency(
    live_server: LiveServer,
    database_engine: Engine,
) -> None:
    """NFR-004: question sent to answer returned within p50 3s / p95 8s on deterministic stack."""
    del database_engine
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        flow = _create_ready_flow(client, "TRANSCRIPT")
        timings: list[float] = []
        for index in range(4):
            started = time.monotonic()
            response = _ask_follow_up(
                client,
                flow,
                text_value=f"When should I take it? {index}",
                token=f"nfr004-token-{index}",
            )
            elapsed = time.monotonic() - started
            assert response.status_code == 200, response.text
            assert response.json()["reply"]["kind"] in (
                "answer",
                "refusal",
                "escalation",
                "emergency",
            )
            timings.append(elapsed)
        timings.sort()
        p50 = timings[len(timings) // 2]
        print(
            f"NFR-004 follow-up latency p50={p50:.3f}s max={timings[-1]:.3f}s "
            f"samples={[round(value, 3) for value in timings]}"
        )
        assert p50 <= 3.0, f"NFR-004 p50 {p50:.3f}s exceeds 3s target"
        assert timings[-1] <= 8.0, f"NFR-004 max {timings[-1]:.3f}s exceeds 8s p95 target"


def test_nfr036_follow_up_retention_boundary_and_purge_timings(
    live_server: LiveServer,
    database_engine: Engine,
) -> None:
    """NFR-036: messages survive 24h audio purge and purge at 14-day expiry/deletion."""
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        flow = _create_ready_flow(client, "TRANSCRIPT")
        cid = flow["consultation_id"]
        ok = _ask_follow_up(
            client, flow, text_value="When should I take it?", token="nfr036-token"
        )
        assert ok.status_code == 200, ok.text
        headers = {"X-Session-Key": flow["session_key"]}

        # 24-hour audio expiry retains conversation content (NFR-035 audio purge).
        audio_past = datetime.now(UTC) - timedelta(minutes=1)
        with database_engine.begin() as connection:
            connection.execute(
                text('UPDATE recordings SET "expiresAt" = :past WHERE "consultationId" = :cid'),
                {"past": audio_past, "cid": cid},
            )
        job_started = time.monotonic()
        script = REPO_ROOT / "infra" / "deploy" / "scripts" / "run-retention-job.py"
        completed = run_command(
            ["uv", "run", "--directory", "server", "python", str(script)],
            env=live_server.server_env,
            timeout=120,
        )
        audio_purge_seconds = time.monotonic() - job_started
        assert completed.returncode == 0, f"{completed.stdout}\n{completed.stderr}"
        conversation = client.get(
            f"/consultations/{cid}/conversation", headers=headers
        )
        assert conversation.status_code == 200, conversation.text
        assert len(conversation.json()["messages"]) == 2
        assert audio_purge_seconds <= 30.0

        # 14-day expiry: just before expiry is accessible, at/after expiry is 410 and purged.
        almost = datetime.now(UTC) + timedelta(hours=1)
        with database_engine.begin() as connection:
            connection.execute(
                text('UPDATE consultations SET "retentionExpiresAt" = :future WHERE id = :cid'),
                {"future": almost, "cid": cid},
            )
            connection.execute(
                text(
                    'UPDATE access_links SET "expiresAt" = :future WHERE "consultationId" = :cid'
                ),
                {"future": almost, "cid": cid},
            )
        assert (
            client.get(f"/consultations/{cid}/conversation", headers=headers).status_code
            == 200
        )
        past = datetime.now(UTC) - timedelta(seconds=1)
        with database_engine.begin() as connection:
            connection.execute(
                text('UPDATE consultations SET "retentionExpiresAt" = :past WHERE id = :cid'),
                {"past": past, "cid": cid},
            )
            connection.execute(
                text(
                    'UPDATE access_links SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"past": past, "cid": cid},
            )
        expired = client.get(f"/consultations/{cid}/conversation", headers=headers)
        assert expired.status_code == 410, expired.text
        job_started = time.monotonic()
        completed = run_command(
            ["uv", "run", "--directory", "server", "python", str(script)],
            env=live_server.server_env,
            timeout=120,
        )
        purge_seconds = time.monotonic() - job_started
        assert completed.returncode == 0, f"{completed.stdout}\n{completed.stderr}"
        assert purge_seconds <= 30.0
        with database_engine.connect() as connection:
            message_count = connection.execute(
                text('SELECT count(*) FROM messages WHERE "consultationId" = :cid'),
                {"cid": cid},
            ).scalar_one()
            citation_count = connection.execute(
                text(
                    'SELECT count(*) FROM message_citations mc JOIN messages m '
                    'ON m.id = mc."messageId" WHERE m."consultationId" = :cid'
                ),
                {"cid": cid},
            ).scalar_one()
            consultation_status = connection.execute(
                text('SELECT status FROM consultations WHERE id = :cid'), {"cid": cid}
            ).scalar_one()
        assert message_count == 0, f"messages remained after 14-day purge: {message_count}"
        assert citation_count == 0
        assert consultation_status == "deleted"
        print(
            f"NFR-036 audio-purge job {audio_purge_seconds:.2f}s, "
            f"14-day purge job {purge_seconds:.2f}s; messages purged at expiry"
        )
