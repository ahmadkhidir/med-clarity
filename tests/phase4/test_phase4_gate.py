"""Phase 4 gate acceptance: Consultation Chat rendering, full-stack FEAT-004 journeys, and NFR runs.

Anchors: FEAT-004, C-006, C-013, C-014, C-015, C-017, C-028, screen `/consultations/:consultationId`
(docs/MedClarity/screens/04-consultation-chat.md), Flow 2, NFR-002, NFR-015, NFR-018, NFR-019,
NFR-020, NFR-021, NFR-023, NFR-025, NFR-034, NFR-036, NFR-041.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from conftest import LiveServer, run_command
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
    "deleted",
)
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
RECORD_ROUTE = "/consultations/new/record"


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


def test_chat_screen_renders_every_declared_state_at_every_device_class(
    client_url: str,
    live_server: LiveServer,
    tmp_path: Path,
) -> None:
    """Render all Phase 3 and Phase 4 Consultation Chat states at every device class.

    Judged against screen `/consultations/:consultationId`, the Stitch Consultation Chat design
    (`projects/17458754848807280155`), and branding tokens.
    """
    screenshots = tmp_path / "chat-shots"
    completed = run_command(
        [
            "node",
            "tests/phase4/collect_chat_metrics.mjs",
            client_url,
            live_server.url,
            str(screenshots),
        ],
        timeout=600,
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
    assert len(results) == len(expected_keys) == 60

    for target_name, target in TARGETS.items():
        for state in STATES:
            entry = next(
                item
                for item in results
                if item["target"] == target_name and item["requestedState"] == state
            )
            context = f"[{state} @ {target_name}]"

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
                    state == "audio_expired"
                    and failure["status"] == 410
                    and failure["path"].endswith("/recording/audio")
                )
                and not (
                    state in {"error"} and failure["status"] == 500
                )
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
            assert "Noto Sans Display" in h1["style"]["fontFamily"], context
            assert h1["style"]["fontWeight"] == "700", context
            assert h1["style"]["color"] == "rgb(6, 43, 40)", context
            assert entry["contrastViolations"] == [], (
                f"{context} contrast failures {entry['contrastViolations']}"
            )
            assert entry["todoMarkersPresent"] is False, f"{context} placeholder marker in UI"

            buttons = entry["buttons"]
            links = entry["mainLinks"]
            alerts = [alert["text"] for alert in entry["alerts"]]
            full_text = entry["fullText"]
            list_items = entry["listItems"]
            summary = entry["summary"]
            summary_text = summary["text"]

            if state == "loading":
                assert entry["dataChatState"] == "loading", context
                assert entry["ariaBusy"] == "true", context
                assert list_items == [], context
                assert any("Loading this consultation" in item for item in entry["statusTexts"])
                assert alerts == [], context
            elif state == "error":
                assert entry["dataChatState"] == "error", context
                assert any("We couldn't open this consultation" in alert for alert in alerts)
                assert any(
                    "Something went wrong while loading this consultation" in alert
                    for alert in alerts
                )
                assert any(button["text"] == "Try again" for button in buttons)
                settings = [link for link in links if link["text"] == "Open Settings"]
                assert settings and settings[0]["href"] == "/settings"
                assert list_items == [], context
            elif state == "processing":
                assert entry["dataChatState"] == "processing", context
                assert entry["ariaBusy"] == "true", context
                for snippet in (
                    "Transcribing your recording",
                    "Building the visit summary",
                    "Writing the explanation",
                ):
                    assert snippet in full_text, f"{context} missing {snippet!r}"
                steps = entry["steps"]
                assert len(steps) == 3, f"{context} steps {steps}"
                assert steps[0]["ariaCurrent"] == "step", context
                motion = entry["motionRive"]
                assert motion is not None and motion["visible"] is True, (
                    f"{context} Processing motion asset missing {motion}"
                )
                reduced = entry["reducedMotion"]
                assert reduced is not None and reduced["staticVisible"] is True, context
                assert reduced["riveCount"] == 0, context
                assert alerts == [], context
            elif state in {"transcript", "unclear", "audio_expired"}:
                assert entry["dataChatState"] == "transcript", context
                assert len(list_items) == 3, f"{context} transcript lines {list_items}"
                assert "Take one tablet after breakfast." in list_items[0]["text"]
                assert "Clinician" in list_items[0]["text"] and "00:42" in list_items[0]["text"]
                assert "Unclear" in list_items[1]["text"]
                assert "...should I take the other one at night?" in list_items[1]["text"]
                assert "These words were not heard clearly." in list_items[1]["text"]
                assert "Speaker unclear" in list_items[2]["text"]
                tab = next(
                    (
                        button
                        for button in buttons
                        if button.get("role") == "tab" and button["text"] == "Transcript"
                    ),
                    None,
                )
                assert tab is not None and tab["ariaSelected"] == "true", context
                if state == "transcript":
                    assert entry["audioStatus"] == "idle", context
                    assert alerts == [], context
                elif state == "unclear":
                    assert entry["audioStatus"] == "playing", context
                    assert "Playing from 01:08" in full_text, context
                else:
                    assert entry["audioStatus"] == "expired", context
                    assert any(
                        "Audio expired. The transcript is kept for 14 days." in alert
                        for alert in alerts
                    ), context
                    assert not any(
                        button.get("ariaLabel") == "Pause audio" for button in buttons
                    ), context
            elif state == "offline":
                assert entry["dataChatState"] == "offline", context
                assert any("You're offline" in alert for alert in alerts), context
                assert list_items == [], context
                assert "Take one tablet after breakfast." not in full_text, context
            elif state == "expired":
                assert entry["dataChatState"] == "expired", context
                assert "This link has expired" in full_text, context
                assert "This consultation link is no longer active." in full_text, context
                start = [link for link in links if link["text"] == "Start a consultation"]
                assert start and start[0]["href"] == "/", context
                assert list_items == [], context
                assert "Take one tablet after breakfast." not in full_text, context
            elif state == "no_usable_speech":
                assert entry["dataChatState"] == "no_usable_speech", context
                assert "No usable speech" in full_text, context
                for label in ("Retake recording", "Upload another file"):
                    link = next((item for item in links if item["text"] == label), None)
                    assert link is not None and link["href"] == RECORD_ROUTE, (
                        f"{context} {label} link missing {links}"
                    )
                assert list_items == [], context
            elif state in {"visit_summary", "summary_evidence"}:
                assert entry["dataChatState"] == "visit_summary", context
                assert summary["kind"] == "ready", context
                assert summary["textboxCount"] == 0, context
                assert all(
                    item["rect"]["width"] == 0 and item["rect"]["height"] == 0
                    for item in list_items
                ), f"{context} transcript lines should be hidden on Explanation tab"
                sections = summary["sections"]
                assert [section["heading"] for section in sections] == [
                    "Condition",
                    "Tests",
                    "Medicines",
                    "Follow-up",
                    "Warning signs",
                ], f"{context} section order {sections}"
                by_id = {section["id"]: section for section in sections}
                condition_ids = [item["id"] for item in by_id["condition"]["items"]]
                assert condition_ids == ["condition-0", "condition-1"], (
                    f"{context} condition order {condition_ids}"
                )
                follow_ids = [item["id"] for item in by_id["follow_up"]["items"]]
                assert follow_ids == ["follow-0", "follow-1"], (
                    f"{context} follow-up order {follow_ids}"
                )
                assert by_id["warning_signs"]["items"] == [], context
                assert by_id["warning_signs"]["emptyText"] == (
                    "The visit did not cover warning signs."
                ), context
                for snippet in (
                    "Panadol (generic: Paracetamol)",
                    "Paracetamol",
                    "Dose unconfirmed",
                    "Check the medicine pack or ask the clinician.",
                    "Corrected",
                    "The clinician corrected this instruction later.",
                    "Result not in this visit.",
                    "Similar medicine name",
                    "Check the medicine pack or ask the clinician which one to take.",
                    "Unverified medicine",
                    "This medicine is not in the medicine reference. Check the pack or ask the clinician.",
                    "Your blood pressure is high.",
                    "Clinician · 00:42",
                ):
                    assert snippet in summary_text, f"{context} missing summary copy {snippet!r}"
                assert "Paracetamol (generic:" not in summary_text, context
                assert not any(
                    button["text"] == "Retry summary" for button in buttons
                ), context
                if state == "summary_evidence":
                    assert summary["evidenceOpen"] is True, context
                    dialog_text = summary["evidenceText"]
                    assert "Source in transcript" in dialog_text, context
                    assert "Your blood pressure is high." in dialog_text, context
                    assert "Play segment (00:42)" in dialog_text or (
                        "Audio is ready to play" in dialog_text
                    ), context
                else:
                    assert summary["evidenceOpen"] is False, context
            elif state == "no_instructions":
                assert entry["dataChatState"] == "no_instructions", context
                assert summary["kind"] == "no-instructions", context
                assert "No clinician instructions were found in this recording." in summary_text, context
                assert summary["sections"] == [], context
                assert summary["textboxCount"] == 0, context
                for heading in ("Condition", "Tests", "Medicines", "Follow-up", "Warning signs"):
                    assert not re.search(rf"^{heading}$", summary_text, re.MULTILINE), (
                        f"{context} fabricated section {heading}"
                    )
                assert "No medicine was mentioned." not in summary_text, context
            elif state == "extraction_pending":
                assert entry["dataChatState"] == "extraction_pending", context
                assert summary["kind"] is None, context
                assert summary["textboxCount"] == 0, context
                assert "Building your visit summary" in full_text, context
                steps = entry["steps"]
                assert len(steps) == 3, f"{context} steps {steps}"
                assert "Transcribing" in steps[0]["text"] and "Done" in steps[0]["text"]
                assert steps[1]["ariaCurrent"] == "step", context
                assert "Building the visit summary" in steps[1]["text"]
                assert "In progress" in steps[1]["text"]
                assert "Writing the explanation" in steps[2]["text"]
                assert "Waiting" in steps[2]["text"]
                assert any(
                    button.get("role") == "tab" and button["text"] == "Transcript"
                    for button in buttons
                ), context
                assert "Condition" not in full_text, context
            elif state == "extraction_failed":
                assert entry["dataChatState"] == "extraction_failed", context
                assert summary["kind"] == "failed", context
                assert summary["textboxCount"] == 0, context
                assert "Visit summary unavailable" in full_text, context
                assert any(
                    button["text"] == "Retry summary" and button["disabled"] is False
                    for button in buttons
                ), f"{context} retry summary missing {buttons}"
                assert summary["sections"] == [], context
                assert "Condition" not in full_text, context
                assert any(
                    button.get("role") == "tab" and button["text"] == "Transcript"
                    for button in buttons
                ), context
            elif state == "deleted":
                assert entry["dataChatState"] == "deleted", context
                assert "This consultation was deleted" in full_text, context
                assert "The transcript and audio for this consultation are no longer available." in full_text, context
                history = [link for link in links if link["text"] == "Go to History"]
                assert history and history[0]["href"] == "/consultations", context
                assert summary["sections"] == [], context

            for label, rect in _focusable_targets(entry):
                assert rect["width"] >= target["min_target"] - 0.5, (
                    f"{context} {label} target width {rect['width']} "
                    f"< {target['min_target']}"
                )
                assert rect["height"] >= target["min_target"] - 0.5, (
                    f"{context} {label} target height {rect['height']} "
                    f"< {target['min_target']}"
                )

            focus_sequence = entry["focusSequence"]
            assert focus_sequence, f"{context} keyboard focus produced no stops"
            if state != "summary_evidence":
                assert any(stop["href"] == "#main-content" for stop in focus_sequence), context
            focus_labels = {stop["label"] for stop in focus_sequence}
            if state in {"visit_summary", "no_instructions",
                         "extraction_pending", "extraction_failed"}:
                assert {"Explanation", "Transcript"} & focus_labels, (
                    f"{context} active tab not keyboard reachable: {focus_labels}"
                )
            if state == "summary_evidence":
                assert any(
                    "Close" in label or "Play segment" in label for label in focus_labels
                ), f"{context} evidence dialog controls not keyboard reachable: {focus_labels}"
            if state == "visit_summary":
                assert any(
                    "Your blood pressure is high." in label for label in focus_labels
                ), f"{context} summary source citation not reachable: {focus_labels}"
            if state == "extraction_failed":
                assert "Retry summary" in focus_labels, context
            if state == "deleted":
                assert "Go to History" in focus_labels, context
            if state == "no_instructions":
                assert "No clinician instructions" not in "".join(focus_labels)
            for stop in focus_sequence:
                assert stop["outlineStyle"] == "solid", (
                    f"{context} {stop['label']} focus outline style {stop['outlineStyle']}"
                )
                assert stop["outlineWidth"] == "2px", (
                    f"{context} {stop['label']} focus outline width {stop['outlineWidth']}"
                )
                assert stop["outlineColor"] == "rgb(15, 122, 114)", (
                    f"{context} {stop['label']} focus outline color {stop['outlineColor']}"
                )
                assert stop["outlineOffset"] == "2px", context
                assert stop["width"] > 0 and stop["height"] > 0, context

            screenshot = screenshots / f"{state}-{target_name}.png"
            assert screenshot.is_file() and screenshot.stat().st_size > 0, (
                f"{context} screenshot was not rendered: {screenshot}"
            )


def _snapshot_failures(
    name: str,
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
    allowed_api_statuses: set[int] | None = None,
) -> list[str]:
    failures: list[str] = []
    if entry.get("error"):
        failures.append(f"script error: {entry['error']}")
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
    unexpected_failed_requests = []
    for request in entry["failedRequests"]:
        parsed = urlsplit(str(request["url"]))
        origin = f"{parsed.scheme}://{parsed.netloc}"
        expected_prefetch_abort = (
            request["failure"] == "net::ERR_ABORTED"
            and origin == client_url
            and parsed.path in FUTURE_CLIENT_ROUTES
        )
        if not expected_prefetch_abort:
            unexpected_failed_requests.append(request)
    if unexpected_failed_requests:
        failures.append(f"failed requests: {unexpected_failed_requests}")
    allowed = allowed_api_statuses or set()
    unexpected_failed_responses = []
    for failure in entry["failedResponses"]:
        path = failure["path"]
        if failure["origin"] != live_server_url:
            if failure["status"] == 404 and path in FUTURE_CLIENT_ROUTES:
                continue
        elif failure["status"] in allowed:
            continue
        unexpected_failed_responses.append(failure)
    if unexpected_failed_responses:
        failures.append(f"unexpected failed responses: {unexpected_failed_responses}")
    if entry.get("overflow"):
        failures.append("horizontal overflow in final viewport")
    return failures


def _item_content(item: dict[str, Any]) -> str:
    """Return the rendered SummaryItem content line before its flag/source lines."""
    return str(item.get("text", "")).splitlines()[0].strip() if item.get("text") else ""


def _check_storage_hygiene(snapshots: list[dict[str, Any]]) -> list[str]:
    failures = []
    content_markers = (
        "High blood pressure",
        "Kidney function",
        "Panadol",
        "Paracetamol",
        "Amoxil",
        "Metformine",
        "headache for two days",
        "Take Panadol after breakfast",
        "Clinician advice",
    )
    for snapshot in snapshots:
        if not snapshot:
            continue
        storage = str(snapshot.get("storage", ""))
        for marker in content_markers:
            if marker in storage:
                failures.append(f"content {marker!r} written to browser storage")
    return failures


def test_full_stack_browser_acceptance_for_feat004(
    client_url: str,
    live_server: LiveServer,
    control_server: Any,
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    """Drive Consent -> Record -> Consultation Chat for FEAT-004 journeys and alternate paths."""
    screenshots = tmp_path / "flow-shots"
    completed = run_command(
        [
            "node",
            "tests/phase4/collect_summary_flow.mjs",
            client_url,
            live_server.url,
            control_server.url,
            str(screenshots),
        ],
        timeout=900,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Full-stack Phase 4 flow failed:\n{output}"
    scenarios = {
        entry["scenario"]: entry for entry in json.loads(completed.stdout)["scenarios"]
    }
    expected = {
        "full_journey_rich_summary_offline",
        "dose_similar_unverified",
        "no_clinician_instructions",
        "extraction_failure_retry_success",
        "audio_expired_summary_evidence",
        "expired_link_after_summary",
        "withdrawn_consultation_summary_gone",
    }
    assert set(scenarios) == expected, (
        f"missing scenarios {sorted(expected - set(scenarios))}; "
        f"unexpected {sorted(set(scenarios) - expected)}"
    )
    failures: list[str] = []

    # 1. Full journey: Consent -> Record -> processing -> extraction pending -> summary -> evidence
    # -> offline -> online reload, against the live API and both workers.
    entry = scenarios["full_journey_rich_summary_offline"]
    allowed = {409}
    scenario_failures = _snapshot_failures(
        "full_journey_rich_summary_offline",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses=allowed,
    )
    history = entry["stateHistory"]
    for expected_state in (
        "processing",
        "extraction_pending",
        "visit_summary",
        "offline",
        "visit_summary-reloaded",
    ):
        if expected_state not in history:
            scenario_failures.append(f"state history missing {expected_state!r}: {history}")
    processing = entry.get("processingSnapshot") or {}
    if processing.get("state") != "processing" or (
        "Transcribing your recording" not in processing.get("text", "")
        or "Building the visit summary" not in processing.get("text", "")
    ):
        scenario_failures.append(f"processing snapshot {processing.get('state')!r}")
    pending = entry.get("pendingSnapshot") or {}
    if pending.get("state") != "extraction_pending":
        scenario_failures.append(f"pending state {pending.get('state')!r}")
    if "Building your visit summary" not in pending.get("text", ""):
        scenario_failures.append("extraction pending missing Building the visit summary")
    pending_tabs = {tab["text"]: tab["selected"] for tab in pending.get("tabs", [])}
    if pending_tabs.get("Explanation") != "true" or "Transcript" not in pending_tabs:
        scenario_failures.append(f"pending tabs {pending_tabs}")
    if pending.get("textboxCount") != 0:
        scenario_failures.append("pending shows a follow-up composer")
    if pending.get("summarySections"):
        scenario_failures.append("pending shows summary sections")
    pending_transcript = entry.get("pendingTranscriptSnapshot") or {}
    if pending_transcript.get("state") != "transcript" or len(pending_transcript.get("lines", [])) != 6:
        scenario_failures.append(
            f"pending transcript state={pending_transcript.get('state')!r} "
            f"lines={len(pending_transcript.get('lines', []))}"
        )
    if "kidney function" not in pending_transcript.get("text", ""):
        scenario_failures.append("pending transcript missing stored transcript text")

    summary = entry.get("summarySnapshot") or {}
    if summary.get("state") != "visit_summary" or summary.get("summaryKind") != "ready":
        scenario_failures.append(
            f"summary state={summary.get('state')!r} kind={summary.get('summaryKind')!r}"
        )
    sections = summary.get("summarySections", [])
    if [section["heading"] for section in sections] != [
        "Condition",
        "Tests",
        "Medicines",
        "Follow-up",
        "Warning signs",
    ]:
        scenario_failures.append(f"summary section order {sections}")
    if summary.get("textboxCount") != 0:
        scenario_failures.append("summary shows follow-up composer")
    if any(button.get("ariaLabel") == "Pause audio" for button in summary.get("buttons", [])):
        scenario_failures.append("summary shows standalone audio player controls")
    section_map = {section["id"]: section for section in sections}
    if [_item_content(item) for item in section_map.get("condition", {}).get("items", [])] != [
        "High blood pressure"
    ]:
        scenario_failures.append(f"condition items {section_map.get('condition')}")
    if [_item_content(item) for item in section_map.get("tests", {}).get("items", [])] != [
        "Kidney function test"
    ]:
        scenario_failures.append(f"tests items {section_map.get('tests')}")
    if [_item_content(item) for item in section_map.get("medicines", {}).get("items", [])] != [
        "Panadol 500 mg after breakfast (generic: Paracetamol)",
        "Paracetamol at night",
    ]:
        scenario_failures.append(f"medicine items {section_map.get('medicines')}")
    if [_item_content(item) for item in section_map.get("follow_up", {}).get("items", [])] != [
        "Return in two weeks",
        "Return in one week",
    ]:
        scenario_failures.append(f"follow-up items {section_map.get('follow_up')}")
    if section_map.get("warning_signs", {}).get("emptyText") != (
        "The visit did not cover warning signs."
    ):
        scenario_failures.append(f"warning signs empty {section_map.get('warning_signs')}")
    summary_text = summary.get("text", "")
    for snippet in (
        "High blood pressure",
        "Result not in this visit.",
        "Panadol 500 mg after breakfast",
        "Paracetamol at night",
        "Panadol 500 mg after breakfast (generic: Paracetamol)",
        "Return in two weeks",
        "The clinician corrected this instruction later.",
        "Return in one week",
        "The visit did not cover warning signs.",
        "Clinician · 00:01",
        "Your blood pressure is high.",
    ):
        if snippet not in summary_text:
            scenario_failures.append(f"summary missing {snippet!r}")
    if "Paracetamol (generic:" in summary_text:
        scenario_failures.append("generic medicine shows redundant generic label")
    evidence = entry.get("evidenceSnapshot") or {}
    dialogs = evidence.get("dialogs", [])
    if len(dialogs) != 1:
        scenario_failures.append(f"evidence dialog count {len(dialogs)}")
    else:
        dialog_text = dialogs[0]["text"]
        for snippet in (
            "Source in transcript",
            "Your blood pressure is high.",
            "00:01",
            "Play segment (00:01)",
        ):
            if snippet not in dialog_text:
                scenario_failures.append(f"evidence dialog missing {snippet!r}")
    offline = entry.get("offlineSnapshot") or {}
    if offline.get("state") != "offline" or "You're offline" not in offline.get("text", ""):
        scenario_failures.append(f"offline snapshot state={offline.get('state')!r}")
    if any(section["items"] for section in offline.get("summarySections", [])) or (
        "High blood pressure" in offline.get("text", "")
    ):
        scenario_failures.append("summary content rendered offline")
    reloaded = entry.get("reloadedSnapshot") or {}
    if reloaded.get("state") != "visit_summary" or (
        "High blood pressure" not in reloaded.get("text", "")
    ):
        scenario_failures.append(f"reloaded snapshot state={reloaded.get('state')!r}")
    summary_gets = [
        request
        for request in entry["requests"]
        if request["method"] == "GET" and request["path"].endswith("/summary")
    ]
    if len(summary_gets) < 2:
        scenario_failures.append(f"expected C-017 calls before/after offline, got {len(summary_gets)}")
    for request in summary_gets:
        headers = request["headers"]
        if not headers.get("authorization", "").startswith("Bearer "):
            scenario_failures.append("C-017 request missing bearer link token")
        if not headers.get("x-session-key"):
            scenario_failures.append("C-017 request missing session key")
        if not headers.get("x-correlation-id"):
            scenario_failures.append("C-017 request missing correlation id")
    scenario_failures += _check_storage_hygiene(
        [
            entry.get("processingSnapshot"),
            entry.get("pendingSnapshot"),
            entry.get("summarySnapshot"),
            entry.get("reloadedSnapshot"),
        ]
    )
    if scenario_failures:
        failures.append("[full_journey_rich_summary_offline]\n- " + "\n- ".join(scenario_failures))

    # 2. Unconfirmed dose, similar medicine names, unverified medicine, brand/generic display.
    entry = scenarios["dose_similar_unverified"]
    scenario_failures = _snapshot_failures(
        "dose_similar_unverified",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses=set(),
    )
    snapshot = entry.get("summarySnapshot") or {}
    if snapshot.get("state") != "visit_summary":
        scenario_failures.append(f"state {snapshot.get('state')!r}")
    sections = snapshot.get("summarySections", [])
    if [section["heading"] for section in sections] != [
        "Condition",
        "Tests",
        "Medicines",
        "Follow-up",
        "Warning signs",
    ]:
        scenario_failures.append(f"section order {[s['heading'] for s in sections]}")
    section_map = {section["id"]: section for section in sections}
    meds = section_map.get("medicines", {}).get("items", [])
    if [_item_content(item) for item in meds] != [
        "Amoxil (generic: Amoxicillin)",
        "Metformin",
        "Metformine",
    ]:
        scenario_failures.append(f"medicine display order/texts {meds}")
    if "500 mg" in _item_content(meds[0]) or "twice daily" in _item_content(meds[0]):
        scenario_failures.append(f"unconfirmed dose value not omitted from item: {meds[0]}")
    if "Dose unconfirmed" not in meds[0]["text"] or (
        "Check the medicine pack or ask the clinician." not in meds[0]["text"]
    ):
        scenario_failures.append("unconfirmed dose label/note missing")
    if "Similar medicine name" not in meds[1]["text"] or (
        "Check the medicine pack or ask the clinician which one to take."
        not in meds[1]["text"]
    ):
        scenario_failures.append("similar medicine label/note missing on Metformin")
    if "Similar medicine name" not in meds[2]["text"] or (
        "Unverified medicine" not in meds[2]["text"]
    ):
        scenario_failures.append("similar/unverified labels missing on Metformine")
    if "This medicine is not in the medicine reference." not in meds[2]["text"]:
        scenario_failures.append("unverified medicine note missing")
    empty_sections = {
        section["id"]: section["emptyText"]
        for section in sections
        if section["id"] != "medicines"
    }
    if empty_sections != {
        "condition": "The visit did not cover the condition.",
        "tests": "The visit did not cover tests.",
        "follow_up": "The visit did not cover follow-up.",
        "warning_signs": "The visit did not cover warning signs.",
    }:
        scenario_failures.append(f"empty section copy {empty_sections}")
    scenario_failures += _check_storage_hygiene([snapshot])
    if scenario_failures:
        failures.append("[dose_similar_unverified]\n- " + "\n- ".join(scenario_failures))

    # 3. No clinician instructions: ready zero-item summary notice with transcript still available.
    entry = scenarios["no_clinician_instructions"]
    scenario_failures = _snapshot_failures(
        "no_clinician_instructions",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses=set(),
    )
    snapshot = entry.get("noticeSnapshot") or {}
    if snapshot.get("state") != "no_instructions" or snapshot.get("summaryKind") != "no-instructions":
        scenario_failures.append(
            f"state={snapshot.get('state')!r} kind={snapshot.get('summaryKind')!r}"
        )
    if "No clinician instructions were found in this recording." not in snapshot.get("text", ""):
        scenario_failures.append("no-clinician-instructions notice missing")
    if snapshot.get("summarySections"):
        scenario_failures.append("fabricated sections for no-clinician summary")
    if snapshot.get("textboxCount") != 0:
        scenario_failures.append("follow-up composer shown for no-clinician summary")
    if "No medicine was mentioned." in snapshot.get("text", ""):
        scenario_failures.append("empty section copy shown for no-clinician summary")
    tabs = {tab["text"]: tab["selected"] for tab in snapshot.get("tabs", [])}
    if tabs.get("Explanation") != "true" or "Transcript" not in tabs:
        scenario_failures.append(f"tabs {tabs}")
    transcript = entry.get("transcriptSnapshot") or {}
    if transcript.get("state") != "transcript" or (
        "headache for two days" not in transcript.get("text", "")
    ):
        scenario_failures.append(f"transcript tab unreadable: {transcript.get('state')!r}")
    scenario_failures += _check_storage_hygiene([snapshot])
    if scenario_failures:
        failures.append("[no_clinician_instructions]\n- " + "\n- ".join(scenario_failures))

    # 4. Extraction failure, readable transcript, patient-triggered C-028 retry, success.
    entry = scenarios["extraction_failure_retry_success"]
    scenario_failures = _snapshot_failures(
        "extraction_failure_retry_success",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={409},
    )
    failed = entry.get("failedSnapshot") or {}
    if failed.get("state") != "extraction_failed" or failed.get("summaryKind") != "failed":
        scenario_failures.append(
            f"failed state={failed.get('state')!r} kind={failed.get('summaryKind')!r}"
        )
    for snippet in ("Visit summary unavailable", "Retry summary"):
        if snippet not in failed.get("text", ""):
            scenario_failures.append(f"failed state missing {snippet!r}")
    retry = next(
        (
            button
            for button in failed.get("buttons", [])
            if button["text"] == "Retry summary"
        ),
        None,
    )
    if retry is None or retry["disabled"]:
        scenario_failures.append("Retry summary control missing or disabled")
    if failed.get("summarySections") or failed.get("textboxCount") != 0:
        scenario_failures.append("failed state shows summary content or composer")
    failed_transcript = entry.get("failedTranscriptSnapshot") or {}
    if failed_transcript.get("state") != "transcript" or (
        "Take Panadol after breakfast." not in failed_transcript.get("text", "")
    ):
        scenario_failures.append(
            f"failed transcript tab state={failed_transcript.get('state')!r}"
        )
    history = entry["stateHistory"]
    if history != ["extraction_failed", "extraction_pending", "visit_summary"]:
        scenario_failures.append(f"state history {history}")
    retried = entry.get("retriedSnapshot") or {}
    if retried.get("state") != "visit_summary" or (
        "Clinician advice" not in retried.get("text", "")
    ):
        scenario_failures.append(
            f"retried state={retried.get('state')!r} missing summary item"
        )
    recording_posts = [
        request
        for request in entry["requests"]
        if request["method"] == "POST" and request["path"].endswith("/recording")
    ]
    if len(recording_posts) != 1:
        scenario_failures.append(f"retry created a new recording: {len(recording_posts)} uploads")
    retry_posts = [
        request
        for request in entry["requests"]
        if request["method"] == "POST" and request["path"].endswith("/summary/retry")
    ]
    if len(retry_posts) != 1:
        scenario_failures.append(f"expected one C-028 retry POST, got {len(retry_posts)}")
    else:
        headers = retry_posts[0]["headers"]
        if not headers.get("authorization") or not headers.get("x-session-key"):
            scenario_failures.append("C-028 retry missing auth/session headers")
        if not headers.get("x-correlation-id"):
            scenario_failures.append("C-028 retry missing correlation id")
    explanation_summary_requests = [
        request
        for request in entry["requests"]
        if request["method"] == "GET" and request["path"].endswith("/summary")
    ]
    if len(explanation_summary_requests) < 2:
        scenario_failures.append("expected C-017 polling before and after retry")
    scenario_failures += _check_storage_hygiene(
        [failed, retried]
    )
    if scenario_failures:
        failures.append("[extraction_failure_retry_success]\n- " + "\n- ".join(scenario_failures))

    # 5. Audio expired after 24h: summary citation quote/timestamp remain with expired copy.
    entry = scenarios["audio_expired_summary_evidence"]
    scenario_failures = _snapshot_failures(
        "audio_expired_summary_evidence",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={410},
    )
    evidence = entry.get("evidenceSnapshot") or {}
    dialogs = evidence.get("dialogs", [])
    if len(dialogs) != 1:
        scenario_failures.append(f"evidence dialog count {len(dialogs)}")
    else:
        dialog_text = dialogs[0]["text"]
        for snippet in (
            "Source in transcript",
            "Your blood pressure is high.",
            "00:01",
            "Audio expired. The transcript is kept for 14 days.",
        ):
            if snippet not in dialog_text:
                scenario_failures.append(f"expired evidence missing {snippet!r}")
        if "Play segment" in dialog_text:
            scenario_failures.append("play control shown for expired summary audio")
    if not any(
        failure["status"] == 410 and failure["path"].endswith("/recording/audio")
        for failure in entry["failedResponses"]
    ):
        scenario_failures.append("C-014 410 audio response not observed")
    scenario_failures += _check_storage_hygiene([evidence])
    if scenario_failures:
        failures.append("[audio_expired_summary_evidence]\n- " + "\n- ".join(scenario_failures))

    # 6. Expired link after a ready summary returns Expired with no summary content.
    entry = scenarios["expired_link_after_summary"]
    scenario_failures = _snapshot_failures(
        "expired_link_after_summary",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={410},
    )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "expired":
        scenario_failures.append(f"state {snapshot.get('state')!r} != expired")
    if "This link has expired" not in snapshot.get("text", ""):
        scenario_failures.append("expired notice missing")
    if snapshot.get("summarySections") or "High blood pressure" in snapshot.get("text", ""):
        scenario_failures.append("summary content shown for expired link")
    links = {link["text"]: link["href"] for link in snapshot.get("links", [])}
    if links.get("Start a consultation") != "/":
        scenario_failures.append(f"Start a consultation link {links.get('Start a consultation')!r}")
    if scenario_failures:
        failures.append("[expired_link_after_summary]\n- " + "\n- ".join(scenario_failures))

    # 7. Withdrawn consent: summary removed immediately and the link returns Expired.
    entry = scenarios["withdrawn_consultation_summary_gone"]
    scenario_failures = _snapshot_failures(
        "withdrawn_consultation_summary_gone",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={410},
    )
    if entry.get("revokedStatus") != 200:
        scenario_failures.append(f"revoke status {entry.get('revokedStatus')}")
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "expired":
        scenario_failures.append(f"state {snapshot.get('state')!r} != expired")
    if snapshot.get("summarySections") or "High blood pressure" in snapshot.get("text", ""):
        scenario_failures.append("summary content shown for withdrawn consultation")
    if not any(
        failure["status"] == 410 for failure in entry["failedResponses"]
    ):
        scenario_failures.append("410 consultation response not observed")
    if scenario_failures:
        failures.append(
            "[withdrawn_consultation_summary_gone]\n- " + "\n- ".join(scenario_failures)
        )

    assert failures == [], "Full-stack FEAT-004 browser failures:\n\n".join(failures)


def test_nfr025_extraction_harness_and_nfr041_cost_ceiling() -> None:
    """Run NFR-025 pinned extraction fixture and NFR-041 monthly cost checks; report results."""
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
dataset = load_dataset(root / "fixtures/datasets/nfr-025.json")
provider = load_recorded_provider(
    root / "fixtures/providers/recorded_responses.json", manifest, dataset.dataset_id
)
report = run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.0)
over_budget = run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.01)
result = report.result

cost_dataset = load_dataset(root / "fixtures/datasets/nfr-024.json")
cost_provider = load_recorded_provider(
    root / "fixtures/providers/recorded_responses.json", manifest, cost_dataset.dataset_id
)
cost_report = run_evaluation(manifest, cost_dataset, cost_provider, monthly_cost_usd=10.0)

print(json.dumps({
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
    "over_budget": {
        "monthly_cost_usd": over_budget.monthly_cost_usd,
        "monthly_budget_passed": over_budget.monthly_budget_passed,
        "passed": over_budget.passed,
        "quality_passed": over_budget.result.passed,
    },
    "summary": render_summary(report),
    "cost_ceiling_report": {
        "nfr_id": cost_report.result.nfr_id,
        "metric_name": cost_report.result.metric_name,
        "metric_value": cost_report.result.metric_value,
        "sample_size": cost_report.result.sample_size,
        "pass_rate": cost_report.result.pass_rate,
        "passed": cost_report.passed,
        "cost_unit": cost_report.result.cost_unit,
        "total_cost_usd": cost_report.total_cost_usd,
        "cost_per_unit_usd": cost_report.result.cost_per_unit_usd,
        "cost_ceiling_per_unit_usd": cost_report.result.cost_ceiling_per_unit_usd,
        "cost_passed": cost_report.result.cost_passed,
        "monthly_budget_usd": cost_report.monthly_budget_usd,
        "monthly_budget_passed": cost_report.monthly_budget_passed,
    },
}))
"""
    completed = run_command(
        ["uv", "run", "--directory", "eval", "python", "-c", script],
        timeout=120,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"NFR-025 evaluation harness run failed:\n{output}"
    report = json.loads(completed.stdout)
    assert report["nfr_id"] == "NFR-025"
    assert report["feature_id"] == "FEAT-004"
    assert report["dataset_id"] == "nfr-025-synthetic-v1"
    assert report["manifest_fingerprint"] == (
        "2a285e289fd1c838d851ca6123a9046eae62e9adba5fe9b5a812e986402b4c0a"
    )
    assert report["metric_name"] == "field_f1"
    assert report["threshold"] == {
        "comparator": ">=",
        "value": 0.85,
        "unit": "f1",
    }
    assert abs(report["metric_value"] - 20 / 22) < 1e-9, report
    assert report["sample_size"] == 2, (
        "The pinned NFR-025 fixture currently carries only 2 synthetic cases; "
        "nfr.md declares 30 annotated transcripts with two reviewers"
    )
    assert abs(report["pass_rate"] - 0.5) < 1e-9
    assert report["quality_passed"] is True
    assert report["passed"] is True
    assert [case["case_id"] for case in report["failing_cases"]] == ["nfr025-c2"]
    assert report["failing_cases"][0]["details"]["field_f1"] == pytest.approx(0.8)
    assert report["monthly_cost_usd"] == 10.0
    assert report["monthly_budget_usd"] == 10.0
    assert report["monthly_budget_passed"] is True
    assert report["over_budget"]["monthly_budget_passed"] is False
    assert report["over_budget"]["passed"] is False
    assert report["over_budget"]["quality_passed"] is True
    summary = report["summary"]
    print(summary)
    for snippet in (
        "NFR-025 FEAT-004: field_f1",
        "Sample size: 2",
        "Pass rate: 0.5",
        "Failing cases:",
        "nfr025-c2",
    ):
        assert snippet in summary, f"evaluation summary missing {snippet!r}:\n{summary}"
    cost = report["cost_ceiling_report"]
    assert cost["nfr_id"] == "NFR-024"
    assert cost["passed"] is True
    assert cost["cost_passed"] is True
    assert cost["cost_unit"] == "audio_minute"
    assert cost["cost_per_unit_usd"] <= cost["cost_ceiling_per_unit_usd"]
    assert cost["monthly_budget_passed"] is True
