"""Phase 5 gate acceptance: Consultation Chat rendering, FEAT-005 browser journeys, and NFR runs.

Anchors: FEAT-005, C-006, C-013, C-014, C-015, C-017, C-018, C-020, C-028, screen
`/consultations/:consultationId` (docs/MedClarity/screens/04-consultation-chat.md), Flow 2,
NFR-003, NFR-015, NFR-018, NFR-019, NFR-020, NFR-021, NFR-023, NFR-026, NFR-034, NFR-036,
NFR-041.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from conftest import LiveServer, run_command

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
)
EXPLANATION_READY_STATES = {
    "explanation",
    "explanation_evidence",
    "explanation_reference_evidence",
    "explanation_audio_expired",
    "explanation_empty_sections",
    "explanation_ambiguous",
    "explanation_incomplete",
    "explanation_flags",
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
RECORD_ROUTE = "/consultations/new/record"
SECTION_ORDER = ("condition", "tests", "medicines", "follow_up", "warning_signs")
EMPTY_SECTION_COPY = {
    "condition": "The visit did not cover the condition.",
    "tests": "The visit did not cover tests.",
    "medicines": "No medicine was mentioned.",
    "follow_up": "The visit did not cover follow-up.",
    "warning_signs": "The visit did not cover warning signs.",
}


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
    """Render all Phase 3, Phase 4, and Phase 5 Consultation Chat states at every target.

    Judged against screen `/consultations/:consultationId`, the Stitch Consultation Chat design
    (`projects/17458754848807280155`), and branding tokens.
    """
    screenshots = tmp_path / "chat-shots"
    completed = run_command(
        [
            "node",
            "tests/phase5/collect_chat_metrics.mjs",
            client_url,
            live_server.url,
            str(screenshots),
        ],
        timeout=900,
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
    assert len(results) == len(expected_keys) == 100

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
                    state == "explanation_audio_expired"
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
            explanation = entry["explanation"]
            explanation_text = "\n".join(
                statement.get("bodyText", statement["text"])
                for section in explanation["sections"]
                for statement in section["statements"]
            )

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
                assert explanation["state"] == "pending", context
                assert "Writing your explanation" in full_text, context
                assert "The visit summary stays below until it is ready." in full_text, context
                assert explanation["rootKind"] == "pending", context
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
                    assert snippet in summary["text"], f"{context} missing summary copy {snippet!r}"
                assert not any(button["text"] == "Retry summary" for button in buttons), context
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
                assert "No clinician instructions were found in this recording." in summary["text"], context
                assert summary["sections"] == [], context
                assert summary["textboxCount"] == 0, context
                for heading in ("Condition", "Tests", "Medicines", "Follow-up", "Warning signs"):
                    assert not re.search(rf"^{heading}$", summary["text"], re.MULTILINE), (
                        f"{context} fabricated section {heading}"
                    )
                assert "No medicine was mentioned." not in summary["text"], context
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
            elif state == "explanation_pending":
                assert entry["dataChatState"] == "visit_summary", context
                assert explanation["state"] == "pending", context
                assert explanation["rootKind"] == "pending", context
                assert "Writing your explanation" in full_text, context
                assert "The visit summary stays below until it is ready." in full_text, context
                assert "Explanation in progress" in full_text, context
                assert summary["kind"] == "ready", context
                assert len(summary["sections"]) == 5, context
                assert "Your blood pressure is high." in summary["text"], context
                assert not any(button["text"] == "Retry explanation" for button in buttons), context
                assert summary["textboxCount"] == 0, context
            elif state == "explanation_failed":
                assert entry["dataChatState"] == "visit_summary", context
                assert explanation["state"] == "failed", context
                assert explanation["rootKind"] == "failed", context
                assert "Explanation unavailable" in full_text, context
                assert (
                    "The visit summary stays below. Try again to see the explanation."
                    in full_text
                ), context
                assert any(
                    button["text"] == "Retry explanation" and button["disabled"] is False
                    for button in buttons
                ), f"{context} retry explanation missing {buttons}"
                assert summary["kind"] == "ready", context
                assert "Your blood pressure is high." in summary["text"], context
                assert "The dose was not clear" not in explanation_text, context
                assert summary["textboxCount"] == 0, context
            elif state in EXPLANATION_READY_STATES:
                assert entry["dataChatState"] == "explanation", context
                assert explanation["state"] == "ready", context
                assert explanation["rootKind"] == "ready", context
                assert summary["kind"] is None, context
                assert summary["sections"] == [], context
                assert summary["textboxCount"] == 0, context
                sections = explanation["sections"]
                assert [section["id"] for section in sections] == list(SECTION_ORDER), (
                    f"{context} explanation section order {sections}"
                )
                assert [section["heading"] for section in sections] == [
                    "Condition",
                    "Tests",
                    "Medicines",
                    "Follow-up",
                    "Warning signs",
                ], context
                assert not any(
                    button["text"] in {"Retry explanation", "Retry summary"}
                    for button in buttons
                ), context
                assert explanation["hasLanguagePicker"] is False, context
                assert "Audio player" not in full_text, context
                if state == "explanation_empty_sections":
                    for section in sections:
                        assert section["statements"] == [], (context, section)
                        assert section["emptyText"] == EMPTY_SECTION_COPY[section["id"]], (
                            context,
                            section,
                        )
                    assert explanation_text == "", context
                elif state == "explanation_ambiguous":
                    by_id = {section["id"]: section for section in sections}
                    assert "Your blood pressure is high." in by_id["condition"]["statements"][0].get("bodyText", by_id["condition"]["statements"][0]["text"])
                    assert (
                        "The clinician's meaning here is unclear. Ask the clinician to explain it."
                        in by_id["condition"]["statements"][1].get("bodyText", by_id["condition"]["statements"][1]["text"])
                    )
                    assert "Take the added tablet" not in explanation_text, context
                    assert not any("escalat" in alert.lower() for alert in alerts), context
                    assert alerts == [], context
                elif state == "explanation_incomplete":
                    by_id = {section["id"]: section for section in sections}
                    assert "The recording ended before this instruction was finished." in (
                        by_id["follow_up"]["statements"][0].get("bodyText", by_id["follow_up"]["statements"][0]["text"])
                    )
                    assert "The recording ended before this instruction was finished." not in (
                        by_id["condition"]["statements"][0].get("bodyText", by_id["condition"]["statements"][0]["text"])
                    )
                elif state == "explanation_flags":
                    assert (
                        "The dose was not clear in this recording. Check the medicine pack or ask the clinician."
                        in explanation_text
                    ), context
                    assert (
                        "This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take."
                        in explanation_text
                    ), context
                    assert (
                        "This medicine is not in the medicine reference. Check the pack or ask the clinician."
                        in explanation_text
                    ), context
                    assert "500 mg" not in explanation_text, context
                    assert "twice daily" not in explanation_text, context
                else:
                    by_id = {section["id"]: section for section in sections}
                    assert by_id["condition"]["statements"], context
                    assert by_id["tests"]["statements"], context
                    assert by_id["medicines"]["statements"], context
                    assert by_id["follow_up"]["statements"], context
                    assert by_id["warning_signs"]["statements"] == [], context
                    assert by_id["warning_signs"]["emptyText"] == (
                        "The visit did not cover warning signs."
                    ), context
                    for snippet in (
                        "Your blood pressure is high.",
                        "The result is not in this visit.",
                        "Panadol (generic: Paracetamol)",
                        "General medicine information: Used for pain and fever.",
                        "The clinician first said Return in two weeks, then corrected it later to Return in one week.",
                    ):
                        assert snippet in explanation_text, (
                            f"{context} missing explanation copy {snippet!r}"
                        )
                    assert not any(
                        section["emptyText"] for section in sections[:4]
                    ), context
                    citation_kinds = {
                        citation["kind"]
                        for section in sections
                        for statement in section["statements"]
                        for citation in statement["citations"]
                    }
                    assert {"transcript", "reference"} <= citation_kinds, context

                if state == "explanation_evidence":
                    assert explanation["evidenceOpen"] is True, context
                    dialog_text = explanation["evidenceText"]
                    assert "Source in transcript" in dialog_text, context
                    assert "Your blood pressure is high." in dialog_text, context
                    assert "00:42" in dialog_text, context
                    assert "Pause segment" in dialog_text or "Playing from" in dialog_text, context
                    assert all(
                        button["targetRect"]["width"] >= target["min_target"] - 0.5
                        and button["targetRect"]["height"] >= target["min_target"] - 0.5
                        for button in explanation["evidenceButtons"]
                        if button["visible"]
                    ), f"{context} evidence buttons undersized {explanation['evidenceButtons']}"
                elif state == "explanation_reference_evidence":
                    assert explanation["evidenceOpen"] is True, context
                    dialog_text = explanation["evidenceText"]
                    assert "General medicine information" in dialog_text, context
                    assert "Used for pain and fever." in dialog_text, context
                    assert "Play segment" not in dialog_text, context
                    assert "Pause segment" not in dialog_text, context
                    assert "Audio expired" not in dialog_text, context
                    assert not re.search(r"\b\d{2}:\d{2}\b", dialog_text), dialog_text
                    assert all(
                        button["text"] == "Close"
                        for button in explanation["evidenceButtons"]
                        if button["visible"]
                    ), f"{context} reference evidence has play controls {explanation['evidenceButtons']}"
                    assert all(
                        button["targetRect"]["width"] >= target["min_target"] - 0.5
                        and button["targetRect"]["height"] >= target["min_target"] - 0.5
                        for button in explanation["evidenceButtons"]
                        if button["visible"]
                    ), f"{context} evidence buttons undersized {explanation['evidenceButtons']}"
                elif state == "explanation_audio_expired":
                    assert explanation["evidenceOpen"] is True, context
                    dialog_text = explanation["evidenceText"]
                    assert "Audio expired. The transcript is kept for 14 days." in dialog_text, context
                    assert "Your blood pressure is high." in dialog_text, context
                    assert "00:42" in dialog_text, context
                    assert "Play segment" not in dialog_text, context
                    assert "Pause segment" not in dialog_text, context
                    assert all(
                        button["targetRect"]["width"] >= target["min_target"] - 0.5
                        and button["targetRect"]["height"] >= target["min_target"] - 0.5
                        for button in explanation["evidenceButtons"]
                        if button["visible"]
                    ), f"{context} evidence buttons undersized {explanation['evidenceButtons']}"
                else:
                    assert explanation["evidenceOpen"] is False, context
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
            if state not in {
                "summary_evidence",
                "explanation_evidence",
                "explanation_reference_evidence",
                "explanation_audio_expired",
            }:
                assert any(stop["href"] == "#main-content" for stop in focus_sequence), context
            focus_labels = {stop["label"] for stop in focus_sequence}
            if state in {
                "visit_summary",
                "no_instructions",
                "extraction_pending",
                "extraction_failed",
                "explanation_pending",
                "explanation_failed",
            }:
                assert {"Explanation", "Transcript"} & focus_labels, (
                    f"{context} active tab not keyboard reachable: {focus_labels}"
                )
            if state == "summary_evidence":
                assert any(
                    "Close" in label or "Play segment" in label for label in focus_labels
                ), f"{context} evidence dialog controls not keyboard reachable: {focus_labels}"
            if state in {
                "explanation_evidence",
                "explanation_reference_evidence",
                "explanation_audio_expired",
            }:
                assert "Close" in focus_labels, (
                    f"{context} explanation evidence dialog controls not keyboard reachable: {focus_labels}"
                )
                if state == "explanation_evidence":
                    assert any(
                        "Pause segment" in label or "Playing from" in label
                        for label in focus_labels
                    ), f"{context} evidence playback control not keyboard reachable: {focus_labels}"
            if state in {"visit_summary", "explanation_pending", "explanation_failed"}:
                assert any(
                    "Your blood pressure is high." in label for label in focus_labels
                ), f"{context} summary source citation not reachable: {focus_labels}"
            if state == "explanation_failed":
                assert "Retry explanation" in focus_labels, context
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
    scenario: str,
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
    allowed_api_statuses: set[int],
) -> list[str]:
    failures: list[str] = []
    if entry.get("error"):
        failures.append(f"scenario error: {entry['error']}")
    if entry.get("pageErrors"):
        failures.append(f"page errors: {entry['pageErrors']}")
    console_errors = [
        message
        for message in entry.get("consoleErrors", [])
        if not re.fullmatch(
            r"Failed to load resource: the server responded with a status of \d+.*",
            message,
        )
    ]
    if console_errors:
        failures.append(f"console errors: {console_errors}")
    for failure in entry.get("failedResponses", []):
        origin = failure.get("origin")
        if origin == client_url and failure["path"] in FUTURE_CLIENT_ROUTES:
            continue
        if origin == live_server_url and failure["status"] in allowed_api_statuses:
            continue
        if origin == client_url and failure["status"] == 404:
            continue
        failures.append(
            f"unexpected failed response {failure['status']} at {origin}{failure['path']}"
        )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("overflow"):
        failures.append(f"horizontal overflow in {scenario}")
    storage = snapshot.get("storage", "")
    for secret in (
        "blood pressure",
        "Take one tablet",
        "Panadol",
        "Paracetamol",
        "Amoxil",
        "Metformine",
        "General medicine information",
        "The clinician first said",
        "Audio expired",
    ):
        if secret in storage:
            failures.append(f"consultation content leaked into browser storage: {secret!r}")
    if entry.get("requests"):
        for request in entry["requests"]:
            if request.get("method") == "OPTIONS":
                continue
            headers = request.get("headers", {})
            if "authorization" in headers and not headers["authorization"].startswith("Bearer "):
                failures.append("unexpected authorization header shape")
    return failures


def test_full_stack_browser_acceptance_for_feat005(
    client_url: str,
    live_server: LiveServer,
    control_server: Any,
    tmp_path: Path,
) -> None:
    """Drive FEAT-005 journeys and alternate paths against the shipped stack."""
    screenshots = tmp_path / "feat005-flow"
    completed = run_command(
        [
            "node",
            "tests/phase5/collect_explanation_flow.mjs",
            client_url,
            live_server.url,
            control_server.url,
            str(screenshots),
        ],
        timeout=1200,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"FEAT-005 browser collection failed:\n{output}"
    payload = json.loads(completed.stdout)
    scenarios = {entry["scenario"]: entry for entry in payload["scenarios"]}
    expected = {
        "explanation_journey_pending_ready_evidence_offline",
        "dose_similar_unverified_flags",
        "empty_sections_unsupported_omission",
        "ambiguous_explanation",
        "incomplete_ending_explanation",
        "explanation_failure_retry_success",
        "audio_expired_explanation_evidence",
        "expired_link_after_explanation",
        "deleted_explanation_consultation",
        "withdrawn_explanation_expired",
        "no_clinician_instructions",
        "no_usable_speech",
    }
    assert set(scenarios) == expected, sorted(set(scenarios) ^ expected)
    failures: list[str] = []

    # 1. Full journey: pending notice over retained summary -> ready replaces summary ->
    # transcript evidence plays -> reference evidence has no audio -> offline -> reload.
    entry = scenarios["explanation_journey_pending_ready_evidence_offline"]
    scenario_failures = _snapshot_failures(
        "explanation_journey_pending_ready_evidence_offline",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={409, 410},
    )
    history = entry.get("stateHistory", [])
    for state in (
        "processing",
        "extraction_pending",
        "visit_summary",
        "explanation_pending",
        "explanation",
        "offline",
        "explanation-reloaded",
    ):
        if state not in history:
            scenario_failures.append(f"state history missing {state}: {history}")
    pending = entry.get("pendingSnapshot") or {}
    if pending.get("state") != "visit_summary" or pending.get("explanationState") != "pending":
        scenario_failures.append(
            f"pending state {pending.get('state')}/{pending.get('explanationState')}"
        )
    pending_text = pending.get("text", "")
    for snippet in (
        "Writing your explanation",
        "The visit summary stays below until it is ready.",
        "Your blood pressure is high.",
    ):
        if snippet not in pending_text:
            scenario_failures.append(f"pending copy missing {snippet!r}")
    if pending.get("summaryKind") != "ready":
        scenario_failures.append(f"pending summary retained kind {pending.get('summaryKind')!r}")
    if pending.get("explanationRootKind") != "pending":
        scenario_failures.append(
            f"pending explanation root {pending.get('explanationRootKind')!r} != pending"
        )
    if pending.get("textboxCount", 0) != 0:
        scenario_failures.append("follow-up composer rendered while pending")
    ready = entry.get("readySnapshot") or {}
    if ready.get("state") != "explanation" or ready.get("explanationRootKind") != "ready":
        scenario_failures.append(
            f"ready state {ready.get('state')}/{ready.get('explanationRootKind')}"
        )
    if ready.get("summaryKind") is not None or ready.get("summarySections"):
        scenario_failures.append("visit summary still rendered after explanation ready")
    ready_text = ready.get("text", "")
    for snippet in (
        "Your blood pressure is high.",
        "The result is not in this visit.",
        "Panadol (generic: Paracetamol)",
        "General medicine information: Used for pain and fever.",
        "The clinician first said Return in two weeks, then corrected it later to Return in one week.",
    ):
        if snippet not in ready_text:
            scenario_failures.append(f"ready explanation missing {snippet!r}")
    if "The visit did not cover warning signs." not in ready_text:
        scenario_failures.append("empty warning-signs section copy missing")
    if ready.get("textboxCount", 0) != 0:
        scenario_failures.append("follow-up composer rendered in FEAT-005 explanation state")
    section_ids = [section["id"] for section in ready.get("explanationSections", [])]
    if section_ids != list(SECTION_ORDER):
        scenario_failures.append(f"explanation section order {section_ids}")
    transcript_evidence = entry.get("transcriptEvidenceSnapshot") or {}
    evidence_text = transcript_evidence.get("explanationEvidenceText", "")
    if not transcript_evidence.get("explanationEvidenceOpen"):
        scenario_failures.append("transcript citation evidence did not open")
    for snippet in (
        "Source in transcript",
        "Your blood pressure is high.",
        "00:01",
        "Pause segment",
    ):
        if snippet not in evidence_text:
            scenario_failures.append(f"transcript evidence missing {snippet!r}")
    audio = transcript_evidence.get("audio") or {}
    if audio.get("currentTime") != 1:
        scenario_failures.append(f"audio did not start at cited timestamp: {audio}")
    if audio.get("playCalls", 0) < 1:
        scenario_failures.append(f"audio did not play from citation: {audio}")
    reference_evidence = entry.get("referenceEvidenceSnapshot") or {}
    ref_text = reference_evidence.get("explanationEvidenceText", "")
    if not reference_evidence.get("explanationEvidenceOpen"):
        scenario_failures.append("reference citation evidence did not open")
    for snippet in ("General medicine information", "Used for pain and fever."):
        if snippet not in ref_text:
            scenario_failures.append(f"reference evidence missing {snippet!r}")
    if any(
        marker in ref_text
        for marker in ("Play segment", "Pause segment", "Audio expired")
    ):
        scenario_failures.append(f"reference evidence has audio control: {ref_text!r}")
    ref_buttons = [
        button
        for button in reference_evidence.get("explanationEvidenceButtons", [])
        if button.get("text") != "Close"
    ]
    if ref_buttons:
        scenario_failures.append(f"reference evidence buttons {ref_buttons}")
    offline = entry.get("offlineSnapshot") or {}
    if offline.get("state") != "offline":
        scenario_failures.append(f"offline state {offline.get('state')!r}")
    if "Your blood pressure is high." in offline.get("text", ""):
        scenario_failures.append("explanation content visible while offline")
    reloaded = entry.get("reloadedSnapshot") or {}
    if reloaded.get("state") != "explanation" or reloaded.get("explanationRootKind") != "ready":
        scenario_failures.append(
            f"reloaded state {reloaded.get('state')}/{reloaded.get('explanationRootKind')}"
        )
    if scenario_failures:
        failures.append("[journey]\n- " + "\n- ".join(scenario_failures))

    # 2. Settled flags: unconfirmed dose, similar names, unverified, generic brand/generic.
    entry = scenarios["dose_similar_unverified_flags"]
    scenario_failures = _snapshot_failures(
        "dose_similar_unverified_flags",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses=set(),
    )
    snapshot = entry.get("readySnapshot") or {}
    full_text = snapshot.get("text", "")
    for snippet in (
        "Amoxil (generic: Amoxicillin)",
        "The dose was not clear in this recording. Check the medicine pack or ask the clinician.",
        "This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take.",
        "This medicine is not in the medicine reference. Check the pack or ask the clinician.",
    ):
        if snippet not in full_text:
            scenario_failures.append(f"flags copy missing {snippet!r}")
    amoxil_statement = next(
        (
            statement.get("bodyText", statement["text"])
            for section in snapshot.get("explanationSections", [])
            for statement in section["statements"]
            if "Amoxil" in statement.get("bodyText", statement["text"])
        ),
        "",
    )
    if "500 mg" in amoxil_statement or "twice daily" in amoxil_statement:
        scenario_failures.append(f"unconfirmed dose value shown: {amoxil_statement!r}")
    if "(generic: Metformin)" in full_text:
        scenario_failures.append("redundant generic label for spoken generic")
    if scenario_failures:
        failures.append("[dose_similar_unverified_flags]\n- " + "\n- ".join(scenario_failures))

    # 3. Empty sections and unsupported omission copy.
    entry = scenarios["empty_sections_unsupported_omission"]
    scenario_failures = _snapshot_failures(
        "empty_sections_unsupported_omission",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={404},
    )
    snapshot = entry.get("readySnapshot") or {}
    sections = {section["id"]: section for section in snapshot.get("explanationSections", [])}
    if not sections.get("condition", {}).get("statements"):
        scenario_failures.append("condition statement missing")
    for section_id in ("tests", "medicines", "follow_up", "warning_signs"):
        empty_text = sections.get(section_id, {}).get("emptyText")
        if empty_text != EMPTY_SECTION_COPY[section_id]:
            scenario_failures.append(
                f"{section_id} empty copy {empty_text!r} != {EMPTY_SECTION_COPY[section_id]!r}"
            )
    if "Unsupported fabricated claim" in snapshot.get("text", ""):
        scenario_failures.append("unsupported claim shown in explanation")
    if scenario_failures:
        failures.append("[empty_sections]\n- " + "\n- ".join(scenario_failures))

    # 4. Ambiguous statement wording and source quote evidence.
    entry = scenarios["ambiguous_explanation"]
    scenario_failures = _snapshot_failures(
        "ambiguous_explanation",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses=set(),
    )
    snapshot = entry.get("readySnapshot") or {}
    ambiguous_text = snapshot.get("text", "")
    if "The clinician's meaning here is unclear. Ask the clinician to explain it." not in ambiguous_text:
        scenario_failures.append("ambiguity fixed wording missing")
    if "Take the added tablet" in ambiguous_text:
        scenario_failures.append("ambiguous claim presented as confirmed")
    if any("escalat" in alert.lower() for alert in snapshot.get("alerts", [])):
        scenario_failures.append("escalation card shown for ambiguous explanation")
    evidence = entry.get("evidenceSnapshot") or {}
    if "feel dizzy" not in evidence.get("explanationEvidenceText", ""):
        scenario_failures.append("ambiguous source quote missing from evidence")
    if scenario_failures:
        failures.append("[ambiguous]\n- " + "\n- ".join(scenario_failures))

    # 5. Incomplete ending fixed wording.
    entry = scenarios["incomplete_ending_explanation"]
    scenario_failures = _snapshot_failures(
        "incomplete_ending_explanation",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses=set(),
    )
    snapshot = entry.get("readySnapshot") or {}
    sections = {section["id"]: section for section in snapshot.get("explanationSections", [])}
    follow_text = " ".join(
        statement.get("bodyText", statement["text"])
        for statement in sections.get("follow_up", {}).get("statements", [])
    )
    if (
        "The recording ended before this instruction was finished. Check with the clinician before acting on it."
        not in follow_text
    ):
        scenario_failures.append(f"incomplete ending wording missing: {follow_text!r}")
    condition_text = " ".join(
        statement.get("bodyText", statement["text"])
        for statement in sections.get("condition", {}).get("statements", [])
    )
    if "The recording ended before this instruction was finished." in condition_text:
        scenario_failures.append("incomplete wording applied to non-trailing statement")
    if scenario_failures:
        failures.append("[incomplete]\n- " + "\n- ".join(scenario_failures))

    # 6. Failed explanation retains summary and retries through C-020 to ready.
    entry = scenarios["explanation_failure_retry_success"]
    scenario_failures = _snapshot_failures(
        "explanation_failure_retry_success",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={409},
    )
    failed = entry.get("failedSnapshot") or {}
    if failed.get("state") != "visit_summary" or failed.get("explanationState") != "failed":
        scenario_failures.append(
            f"failed state {failed.get('state')}/{failed.get('explanationState')}"
        )
    failed_text = failed.get("text", "")
    for snippet in (
        "Explanation unavailable",
        "The visit summary stays below. Try again to see the explanation.",
        "Retry explanation",
    ):
        if snippet not in failed_text:
            scenario_failures.append(f"failed copy missing {snippet!r}")
    if failed.get("summaryKind") != "ready" or "Clinician advice" not in failed_text:
        scenario_failures.append("visit summary not retained in explanation failed state")
    if failed.get("explanationRootKind") != "failed":
        scenario_failures.append(
            f"failed explanation root {failed.get('explanationRootKind')!r} != failed"
        )
    if not any(
        request.get("method") == "POST" and request.get("path", "").endswith("/explanation/retry")
        for request in entry.get("requests", [])
    ):
        scenario_failures.append("Retry explanation did not call C-020")
    pending_retry = entry.get("retriedPendingSnapshot") or {}
    if pending_retry.get("explanationState") != "pending":
        scenario_failures.append(
            f"retry pending state {pending_retry.get('explanationState')!r}"
        )
    retried = entry.get("retriedSnapshot") or {}
    if retried.get("state") != "explanation" or retried.get("explanationRootKind") != "ready":
        scenario_failures.append(
            f"retried state {retried.get('state')}/{retried.get('explanationRootKind')}"
        )
    if "Take Panadol" not in retried.get("text", ""):
        scenario_failures.append("retried explanation missing grounded statement")
    if scenario_failures:
        failures.append("[failure_retry]\n- " + "\n- ".join(scenario_failures))

    # 7. Audio-expired transcript citation evidence; reference citation stays audio-free.
    entry = scenarios["audio_expired_explanation_evidence"]
    scenario_failures = _snapshot_failures(
        "audio_expired_explanation_evidence",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={410},
    )
    snapshot = entry.get("evidenceSnapshot") or {}
    evidence_text = snapshot.get("explanationEvidenceText", "")
    for snippet in (
        "Audio expired. The transcript is kept for 14 days.",
        "Your blood pressure is high.",
        "00:01",
    ):
        if snippet not in evidence_text:
            scenario_failures.append(f"audio expired evidence missing {snippet!r}")
    if any(
        marker in evidence_text for marker in ("Play segment", "Pause segment")
    ):
        scenario_failures.append(f"audio expired evidence offers playback: {evidence_text!r}")
    if scenario_failures:
        failures.append("[audio_expired]\n- " + "\n- ".join(scenario_failures))

    # 8. Expired link after explanation is ready hides explanation content.
    entry = scenarios["expired_link_after_explanation"]
    scenario_failures = _snapshot_failures(
        "expired_link_after_explanation",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={410},
    )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "expired":
        scenario_failures.append(f"state {snapshot.get('state')!r} != expired")
    if "Your blood pressure is high." in snapshot.get("text", ""):
        scenario_failures.append("explanation content visible on expired link")
    links = {link["text"]: link["href"] for link in snapshot.get("links", [])}
    if links.get("Start a consultation") != "/":
        scenario_failures.append(f"Start a consultation link {links.get('Start a consultation')!r}")
    if scenario_failures:
        failures.append("[expired_link]\n- " + "\n- ".join(scenario_failures))

    # 9. Deleted consultation shows Deleted and removes explanation server-side.
    entry = scenarios["deleted_explanation_consultation"]
    scenario_failures = _snapshot_failures(
        "deleted_explanation_consultation",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={410},
    )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "deleted":
        scenario_failures.append(f"state {snapshot.get('state')!r} != deleted")
    if "Your blood pressure is high." in snapshot.get("text", ""):
        scenario_failures.append("explanation content visible after deletion")
    after_delete = entry.get("afterDeleteExplanation") or {}
    if after_delete.get("status") != 410:
        scenario_failures.append(
            f"deleted consultation C-018 status {after_delete.get('status')!r} != 410"
        )
    if scenario_failures:
        failures.append("[deleted]\n- " + "\n- ".join(scenario_failures))

    # 10. Withdrawn consent after explanation is ready returns Expired with no content.
    entry = scenarios["withdrawn_explanation_expired"]
    scenario_failures = _snapshot_failures(
        "withdrawn_explanation_expired",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={410},
    )
    if entry.get("revokedStatus") != 200:
        scenario_failures.append(f"revoke status {entry.get('revokedStatus')!r}")
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "expired":
        scenario_failures.append(f"state {snapshot.get('state')!r} != expired")
    if "Your blood pressure is high." in snapshot.get("text", ""):
        scenario_failures.append("explanation content visible after withdrawal")
    if scenario_failures:
        failures.append("[withdrawn]\n- " + "\n- ".join(scenario_failures))

    # 11. No clinician instructions: no Explanation and Transcript remains available.
    entry = scenarios["no_clinician_instructions"]
    scenario_failures = _snapshot_failures(
        "no_clinician_instructions",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses=set(),
    )
    snapshot = entry.get("noticeSnapshot") or {}
    if snapshot.get("state") != "no_instructions":
        scenario_failures.append(f"state {snapshot.get('state')!r} != no_instructions")
    if "No clinician instructions were found in this recording." not in snapshot.get("text", ""):
        scenario_failures.append("no-instructions copy missing")
    if snapshot.get("explanationRootKind") is not None:
        scenario_failures.append("explanation rendered for no-instructions")
    if any(
        heading in snapshot.get("text", "").splitlines()
        for heading in ("Condition", "Tests", "Medicines", "Follow-up", "Warning signs")
    ):
        scenario_failures.append("fabricated five sections for no-instructions")
    transcript = entry.get("transcriptSnapshot") or {}
    if transcript.get("state") != "transcript":
        scenario_failures.append("Transcript tab not available in no-instructions state")
    if scenario_failures:
        failures.append("[no_clinician]\n- " + "\n- ".join(scenario_failures))

    # 12. No usable speech: no transcript, explanation, or escalation card.
    entry = scenarios["no_usable_speech"]
    scenario_failures = _snapshot_failures(
        "no_usable_speech",
        entry,
        client_url=client_url,
        live_server_url=live_server.url,
        allowed_api_statuses={409},
    )
    snapshot = entry.get("snapshot") or {}
    if snapshot.get("state") != "no_usable_speech":
        scenario_failures.append(f"state {snapshot.get('state')!r} != no_usable_speech")
    full_text = snapshot.get("text", "")
    if "No usable speech" not in full_text:
        scenario_failures.append("no usable speech notice missing")
    for label in ("Retake recording", "Upload another file"):
        link = next((item for item in snapshot.get("links", []) if item["text"] == label), None)
        if link is None or link["href"] != RECORD_ROUTE:
            scenario_failures.append(f"{label} link missing or wrong: {link}")
    if snapshot.get("explanationRootKind") is not None:
        scenario_failures.append("explanation rendered for no usable speech")
    if any("escalat" in alert.lower() for alert in snapshot.get("alerts", [])):
        scenario_failures.append("escalation card rendered for no usable speech")
    if scenario_failures:
        failures.append("[no_usable_speech]\n- " + "\n- ".join(scenario_failures))

    assert failures == [], "Full-stack FEAT-005 browser failures:\n\n".join(failures)


def test_nfr026_grounded_explanation_harness_and_nfr041_cost_ceiling() -> None:
    """Run NFR-026 pinned explanation fixture and NFR-041 monthly cost checks; report results."""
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
dataset = load_dataset(root / "fixtures/datasets/nfr-026.json")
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
    "additional_checks": [
        {"name": check.name, "value": check.value, "passed": check.passed,
         "threshold": check.threshold}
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
    assert completed.returncode == 0, f"NFR-026 evaluation harness run failed:\n{output}"
    report = json.loads(completed.stdout)
    assert report["nfr_id"] == "NFR-026"
    assert report["feature_id"] == "FEAT-005"
    assert report["dataset_id"] == "nfr-026-synthetic-v1"
    assert report["manifest_fingerprint"] == (
        "2a285e289fd1c838d851ca6123a9046eae62e9adba5fe9b5a812e986402b4c0a"
    )
    assert report["metric_name"] == "grounded_claim_rate"
    assert report["threshold"] == {"comparator": ">=", "value": 0.95, "unit": "rate"}
    assert report["metric_value"] == pytest.approx(1.0)
    assert report["additional_checks"] == [
        {
            "name": "unsupported_claims_shown",
            "value": 0.0,
            "passed": True,
            "threshold": 0.0,
        }
    ]
    assert report["sample_size"] == 4, (
        "The pinned NFR-026 fixture currently carries only 4 synthetic claims; "
        "nfr.md declares 50 claims from 10 visits with two reviewers"
    )
    assert report["pass_rate"] == pytest.approx(1.0)
    assert report["quality_passed"] is True
    assert report["passed"] is True
    assert report["failing_cases"] == []
    assert report["monthly_cost_usd"] == 10.0
    assert report["monthly_budget_usd"] == 10.0
    assert report["monthly_budget_passed"] is True
    assert report["over_budget"]["monthly_budget_passed"] is False
    assert report["over_budget"]["passed"] is False
    assert report["over_budget"]["quality_passed"] is True
    summary = report["summary"]
    print(summary)
    for snippet in (
        "NFR-026 FEAT-005: grounded_claim_rate",
        "Sample size: 4",
        "Pass rate: 1.0",
        "Check unsupported_claims_shown",
        "Failing cases: none",
    ):
        assert snippet in summary, f"evaluation summary missing {snippet!r}:\n{summary}"
    cost = report["cost_ceiling_report"]
    assert cost["nfr_id"] == "NFR-024"
    assert cost["passed"] is True
    assert cost["cost_passed"] is True
    assert cost["cost_unit"] == "audio_minute"
    assert cost["cost_per_unit_usd"] <= cost["cost_ceiling_per_unit_usd"]
    assert cost["monthly_budget_passed"] is True