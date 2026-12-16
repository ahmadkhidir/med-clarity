"""Phase 2 gate acceptance: Record screen rendering and full-stack FEAT-002 journeys (issue #34).

Anchors: FEAT-002, C-008, C-012, C-013, C-014, screen `/consultations/new/record`
(docs/MedClarity/screens/03-record.md), NFR-020, NFR-021, NFR-034, NFR-035.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from conftest import LiveServer, run_command
from sqlalchemy import text
from sqlalchemy.engine import Engine

STATES = (
    "loading",
    "empty",
    "error",
    "recording",
    "paused",
    "over_ten_minutes",
    "no_speech",
    "too_short",
    "offline",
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
CHAT_ROUTE_RE = re.compile(r"^/consultations/[^/]+$")
CONSENT_ROUTE = "/consultations/new/consent"
RECORD_ROUTE = "/consultations/new/record"


def _by_text(items: list[dict[str, object]], text: str) -> dict[str, object] | None:
    for item in items:
        value = item.get("text") or item.get("ariaLabel")
        if value == text:
            return item
    return None


def _button_by_text(entry: dict[str, object], text: str) -> dict[str, object] | None:
    for button in entry["buttons"]:
        if button["visible"] and button["text"] == text:
            return button
    return None


def _focusable_targets(entry: dict[str, object]) -> list[tuple[str, dict[str, float]]]:
    targets: list[tuple[str, dict[str, float]]] = []
    for button in entry["buttons"]:
        if button["visible"]:
            targets.append((f"button:{button['text']}", button["targetRect"]))
    for link in [*entry["mainLinks"], *entry["headerLinks"]]:
        if link["visible"]:
            label = link.get("ariaLabel") or link.get("text") or "link"
            targets.append((f"link:{label}", link["targetRect"]))
    upload = entry.get("uploadLabel")
    if upload and upload["visible"]:
        targets.append(("upload", upload["targetRect"]))
    return targets


def test_record_screen_renders_every_declared_state_at_every_device_class(
    client_url: str,
    live_server: LiveServer,
    tmp_path: Path,
) -> None:
    """Render all nine Record states at Mobile/Phablet/Tablet/Desktop and judge the result."""
    screenshots = tmp_path / "record-shots"
    completed = run_command(
        [
            "node",
            "tests/phase2/collect_record_metrics.mjs",
            client_url,
            live_server.url,
            str(screenshots),
        ],
        timeout=420,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Record render collection failed:\n{output}"
    payload = json.loads(completed.stdout)
    results = payload["results"]
    expected_keys = {(target, state) for target in TARGETS for state in STATES}
    actual_keys = {(entry["target"], entry["requestedState"]) for entry in results}
    assert actual_keys == expected_keys, (
        f"Missing rendered states/targets: {sorted(expected_keys - actual_keys)}; "
        f"unexpected: {sorted(actual_keys - expected_keys)}"
    )
    assert len(results) == len(expected_keys) == 36

    for target_name, target in TARGETS.items():
        for state in STATES:
            entry = next(
                item
                for item in results
                if item["target"] == target_name and item["requestedState"] == state
            )
            context = f"[{state} @ {target_name}]"

            assert entry["status"] == 200, f"{context} page status {entry['status']}"
            assert entry["pageErrors"] == [], f"{context} uncaught page errors: {entry['pageErrors']}"
            unexpected_failed = [
                failure
                for failure in entry["failedResponses"]
                if not (
                    failure["status"] == 404
                    and failure["path"] in FUTURE_CLIENT_ROUTES
                )
            ]
            assert unexpected_failed == [], f"{context} failed resources: {unexpected_failed}"

            assert entry["htmlLang"] == "en-NG", context
            assert entry["htmlDir"] == "ltr", context
            assert entry["title"] == "Record · MedClarity", (
                f"{context} title {entry['title']!r}"
            )
            assert entry["state"] == state, f"{context} state {entry['state']!r}"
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
            assert entry["mainPaddingLeft"] == target["padding"], (
                f"{context} left margin {entry['mainPaddingLeft']} != {target['padding']}"
            )
            assert entry["mainPaddingRight"] == target["padding"], (
                f"{context} right margin {entry['mainPaddingRight']} != {target['padding']}"
            )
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
            assert entry["todoMarkersPresent"] is False, f"{context} placeholder marker present"

            h1 = entry["h1"]
            assert h1 is not None, f"{context} missing h1"
            assert h1["text"] == "Record consultation", context
            assert h1["style"]["fontSize"] == target["h1_size"], (
                f"{context} h1 size {h1['style']['fontSize']} != {target['h1_size']}"
            )
            assert "Noto Sans Display" in h1["style"]["fontFamily"], context
            assert h1["style"]["fontWeight"] == "700", context
            assert h1["style"]["color"] == "rgb(6, 43, 40)", context

            assert entry["contrastViolations"] == [], (
                f"{context} contrast failures: {entry['contrastViolations']}"
            )

            # Visual Focus: the record control and the recording indicator own the first view
            # in the centerpiece, with upload and the ten-minute rule below.
            title_rect = entry["titleSectionRect"]
            controls_rect = entry["controlsRect"]
            upload_rect = entry["uploadSectionRect"]
            assert title_rect is not None, f"{context} missing title section"
            assert controls_rect is not None, f"{context} missing recording controls section"
            assert upload_rect is not None, f"{context} missing upload/help section"
            assert title_rect["top"] < controls_rect["top"] < upload_rect["top"], (
                f"{context} section order {title_rect['top']}, {controls_rect['top']}, "
                f"{upload_rect['top']}"
            )
            indicator = entry["indicatorChip"]
            assert indicator is not None and indicator["rect"]["width"] > 0, (
                f"{context} recording indicator missing"
            )
            assert indicator["rect"]["top"] >= controls_rect["top"], context
            record_button = entry["recordButton"]
            assert record_button is not None and record_button["visible"] is True, (
                f"{context} record control missing"
            )
            button_rect = record_button["rect"]
            assert abs(button_rect["width"] - 96) <= 1, (
                f"{context} record control width {button_rect['width']} != 96"
            )
            assert abs(button_rect["height"] - 96) <= 1, (
                f"{context} record control height {button_rect['height']} != 96"
            )
            assert record_button["style"]["borderRadius"] in {"999px", "50%", "48px"}, (
                f"{context} record control radius {record_button['style']['borderRadius']}"
            )
            button_center = button_rect["left"] + button_rect["width"] / 2
            controls_center = controls_rect["left"] + controls_rect["width"] / 2
            assert abs(button_center - controls_center) <= 1.5, (
                f"{context} record control not centered: {button_center} vs {controls_center}"
            )
            assert abs(button_center - (main_rect["left"] + main_rect["width"] / 2)) <= 1.5, (
                f"{context} record control off the screen axis"
            )
            assert indicator["rect"]["top"] < button_rect["top"], (
                f"{context} indicator/timer must sit above the record control"
            )
            assert button_rect["top"] < entry["innerHeight"], (
                f"{context} record control below the first viewport"
            )
            timer = entry["timer"]
            assert timer is not None, f"{context} timer missing"
            assert re.fullmatch(r"\d{2}:\d{2} / 10:00", timer["text"]), (
                f"{context} timer text {timer['text']!r}"
            )
            assert (timer["ariaLabel"] or "").startswith("Recording time "), (
                f"{context} timer aria label {timer['ariaLabel']!r}"
            )
            assert entry["uploadLabel"] is not None, f"{context} upload control missing"
            upload_link = _by_text(entry["mainLinks"], "Back to Consent")
            assert upload_link is not None, f"{context} Back to Consent missing"
            assert upload_link["href"] == CONSENT_ROUTE, (
                f"{context} Back to Consent href {upload_link['href']!r}"
            )
            # Upload and the ten-minute rule sit below the centerpiece.
            assert entry["uploadLabel"]["rect"]["top"] > controls_rect["bottom"], (
                f"{context} upload control must sit below recording controls"
            )

            buttons = entry["buttons"]
            status_texts = entry["statusTexts"]
            upload_input = entry["uploadInput"]
            record_button_label = record_button["text"]
            alert = entry["alert"]

            if state == "loading":
                assert entry["ariaBusy"] == "true", f"{context} should be aria-busy"
                assert "Starting recorder…" in status_texts, (
                    f"{context} status texts {status_texts}"
                )
                assert record_button["disabled"] is True, f"{context} record must be disabled"
                assert upload_input["disabled"] is True, f"{context} upload must be disabled"
                assert alert is None, f"{context} unexpected alert"
                assert entry["breatheRing"] is None, f"{context} spinner state has breathe ring"
            elif state == "empty":
                assert entry["ariaBusy"] != "true", context
                assert "Ready to record" in status_texts, f"{context} status {status_texts}"
                assert timer["text"] == "00:00 / 10:00", context
                assert record_button["ariaLabel"] == "Start recording", context
                assert record_button["disabled"] is False, context
                assert upload_input["disabled"] is False, context
                assert record_button_label == "Record", context
                assert _button_by_text(entry, "Pause") is None, context
                assert _button_by_text(entry, "Stop & explain") is None, context
                for snippet in (
                    "Ten-minute limit:",
                    "Recordings stop automatically at 10:00.",
                    "MP3, M4A, WAV, or WebM",
                    "up to 25 MB",
                    "allow microphone access",
                ):
                    assert snippet in entry["fullText"], f"{context} help missing {snippet!r}"
                assert entry["breatheRing"] is None, context
            elif state == "error":
                assert alert is not None, f"{context} missing error banner"
                assert "Microphone access is blocked" in alert["text"], (
                    f"{context} error copy {alert['text']!r}"
                )
                assert "allow microphone access" in alert["text"], context
                assert "upload an audio file instead" in alert["text"], context
                retry = _button_by_text(entry, "Try again")
                assert retry is not None and retry["disabled"] is False, (
                    f"{context} missing enabled Try again"
                )
                assert upload_input["disabled"] is False, f"{context} upload must be offered"
                assert record_button["disabled"] is True, context
                assert entry["breatheRing"] is None, context
            elif state == "recording":
                assert entry["ariaBusy"] != "true", context
                assert "Recording" in status_texts, f"{context} status {status_texts}"
                assert timer["text"] == "00:02 / 10:00", context
                assert record_button["ariaLabel"] == "Recording in progress", context
                assert record_button_label == "Listening", context
                assert record_button["disabled"] is True, context
                assert upload_input["disabled"] is True, context
                pause = _button_by_text(entry, "Pause")
                stop = _button_by_text(entry, "Stop & explain")
                assert pause is not None and pause["disabled"] is False, context
                assert stop is not None and stop["disabled"] is False, context
                assert alert is None, context
                ring = entry["breatheRing"]
                assert ring is not None and ring["visible"] is True, (
                    f"{context} recording breathe ring missing"
                )
                assert ring["style"]["animationName"] != "none", context
                assert ring["style"]["animationDuration"] in {"3s", "3000ms"}, (
                    f"{context} breathe duration {ring['style']['animationDuration']}"
                )
                assert ring["style"]["animationIterationCount"] == "infinite", context
                assert entry["reducedMotion"] is not None, context
                assert entry["reducedMotion"]["animationName"] == "none", (
                    f"{context} reduced-motion ring still animates: {entry['reducedMotion']}"
                )
            elif state == "paused":
                assert entry["ariaBusy"] != "true", context
                assert "Paused" in status_texts, f"{context} status {status_texts}"
                assert timer["text"] == "00:02 / 10:00", context
                assert record_button["ariaLabel"] == "Recording paused", context
                assert record_button_label == "Paused", context
                assert record_button["disabled"] is True, context
                resume = _button_by_text(entry, "Resume")
                stop = _button_by_text(entry, "Stop & explain")
                assert resume is not None and resume["disabled"] is False, context
                assert stop is not None and stop["disabled"] is False, context
                assert upload_input["disabled"] is True, context
                assert entry["breatheRing"] is None, context
            elif state == "over_ten_minutes":
                assert entry["ariaBusy"] == "true", f"{context} limit state should be busy"
                assert "Ten-minute limit reached" in status_texts, (
                    f"{context} status {status_texts}"
                )
                assert timer["text"] == "10:00 / 10:00", context
                assert (
                    "Ten-minute limit reached. Recording stopped automatically and is being "
                    "uploaded."
                ) in entry["fullText"], f"{context} limit notice missing"
                assert record_button["disabled"] is True, context
                assert record_button_label == "Saving…", context
                assert upload_input["disabled"] is True, context
                assert _button_by_text(entry, "Pause") is None, context
                assert _button_by_text(entry, "Stop & explain") is None, context
                assert entry["breatheRing"] is None, context
            elif state == "no_speech":
                assert "No audible speech" in status_texts, f"{context} status {status_texts}"
                assert alert is not None, f"{context} missing no-speech alert"
                assert "No audible speech" in alert["text"], f"{context} alert {alert['text']!r}"
                assert "Try again or upload another file." in alert["text"], context
                retake = _button_by_text(entry, "Retake recording")
                assert retake is not None and retake["disabled"] is False, context
                assert upload_input["disabled"] is False, context
                assert timer["text"] == "00:00 / 10:00", context
                assert entry["breatheRing"] is None, context
            elif state == "too_short":
                assert "Too short" in status_texts, f"{context} status {status_texts}"
                assert (
                    "That recording was shorter than 3 seconds. Record for at least 3 seconds "
                    "and try again."
                ) in entry["fullText"], f"{context} too-short notice missing"
                retake = _button_by_text(entry, "Retake recording")
                assert retake is not None and retake["disabled"] is False, context
                assert upload_input["disabled"] is False, context
                assert alert is None, context
                assert timer["text"] == "00:00 / 10:00", context
            elif state == "offline":
                assert alert is not None, f"{context} missing offline banner"
                assert "You're offline. Recording is paused until you're back online." in (
                    alert["text"]
                ), f"{context} offline copy {alert['text']!r}"
                assert "Paused while offline" in status_texts, (
                    f"{context} status {status_texts}"
                )
                assert timer["text"] == "00:02 / 10:00", context
                resume = _button_by_text(entry, "Resume")
                stop = _button_by_text(entry, "Stop & explain")
                assert resume is not None and resume["disabled"] is True, context
                assert stop is not None and stop["disabled"] is False, context
                assert upload_input["disabled"] is True, context
                assert entry["breatheRing"] is None, context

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
            assert any(stop["href"] == "#main-content" for stop in focus_sequence), (
                f"{context} skip link not reachable"
            )
            assert any(stop.get("ariaLabel") == "MedClarity home" for stop in focus_sequence), (
                f"{context} header home link not reachable"
            )
            labels = {stop["label"] for stop in focus_sequence}
            types = {stop["type"] for stop in focus_sequence}
            if state in {"empty", "error", "no_speech", "too_short"}:
                assert "file" in types, f"{context} upload input not keyboard reachable: {labels}"
            if state == "empty":
                assert "Start recording" in labels, f"{context} record control not reachable"
            if state == "error":
                assert "Try again" in labels, f"{context} retry not reachable"
            if state in {"no_speech", "too_short"}:
                assert "Retake recording" in labels, f"{context} retake not reachable"
            if state == "recording":
                assert "Pause" in labels and "Stop & explain" in labels, (
                    f"{context} recording controls not reachable: {labels}"
                )
            if state in {"paused", "offline"}:
                assert "Stop & explain" in labels, f"{context} stop not reachable: {labels}"
            if state in {"paused"}:
                assert "Resume" in labels, f"{context} resume not reachable: {labels}"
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
                assert stop["outlineOffset"] == "2px", (
                    f"{context} {stop['label']} focus offset {stop['outlineOffset']}"
                )
                assert stop["width"] > 0 and stop["height"] > 0, (
                    f"{context} {stop['label']} has no visible focus box"
                )

            screenshot = screenshots / f"{state}-{target_name}.png"
            assert screenshot.is_file() and screenshot.stat().st_size > 0, (
                f"{context} screenshot was not rendered: {screenshot}"
            )


def _check_flow_scenario(
    name: str,
    entry: dict[str, object],
    *,
    client_url: str,
    live_server_url: str,
    database_engine: Engine,
) -> None:
    context = f"[flow {name}]"
    assert entry.get("error") is None, f"{context} script error: {entry.get('error')}"
    assert entry.get("finishError") is None, f"{context} finish error: {entry.get('finishError')}"
    assert entry["pageErrors"] == [], f"{context} page errors: {entry['pageErrors']}"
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
    assert unexpected_failed_requests == [], (
        f"{context} failed requests: {unexpected_failed_requests}; "
        f"console errors: {entry['consoleErrors']}"
    )
    unexpected_failed = []
    for failure in entry["failedResponses"]:
        path = failure["path"]
        expected_future = (
            failure["status"] == 404
            and (path in FUTURE_CLIENT_ROUTES or bool(CHAT_ROUTE_RE.match(path)))
            and failure["origin"] != live_server_url
        )
        if not expected_future:
            unexpected_failed.append(failure)
    assert unexpected_failed == [], f"{context} unexpected failed responses: {unexpected_failed}"
    assert entry["flow"] is not None, f"{context} consultation flow was not stored"
    assert entry["sessionKey"], f"{context} browser session key was not stored"
    consultation_id = entry["flow"]["consultationId"]
    assert isinstance(consultation_id, str) and consultation_id
    requests = entry["requests"]
    consent_posts = {request["path"] for request in requests if request["method"] == "POST"}
    assert f"/consultations/{consultation_id}/consent/patient" in consent_posts, context
    assert f"/consultations/{consultation_id}/consent/clinician" in consent_posts, context

    recording_requests = [
        request
        for request in requests
        if request["method"] == "POST"
        and request["path"] == f"/consultations/{consultation_id}/recording"
    ]
    with database_engine.connect() as connection:
        recordings = [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, status, "rejectionReason", "durationSeconds", "mimeType", '
                    '"sizeBytes", "objectKey" FROM recordings WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]
        consultation_status = connection.execute(
            text("SELECT status FROM consultations WHERE id = :cid"),
            {"cid": consultation_id},
        ).scalar_one()

    if name == "live_accepted":
        assert entry["states"] == [
            "record:empty",
            "record:recording",
            "record:paused",
            "record:recording-resumed",
        ], f"{context} states {entry['states']}"
        assert "Recording time 00:04 / 10:00" in entry["timers"], (
            f"{context} timers {entry['timers']}"
        )
        assert entry["timers"][0] == entry["timers"][1], (
            f"{context} timer advanced while paused: {entry['timers']}"
        )
        assert "Recording time 00:05 / 10:00" in entry["timers"], (
            f"{context} timers {entry['timers']}"
        )
        assert len(entry["recordingResponses"]) == 1, (
            f"{context} recording responses {entry['recordingResponses']}; "
            f"console {entry['consoleErrors']}"
        )
        upload = entry["recordingResponses"][0]
        assert upload["status"] == 201, f"{context} upload status {upload['status']}"
        recording = upload["body"]["recording"]
        assert recording["status"] == "accepted", context
        assert recording["durationSeconds"] == 5, (
            f"{context} uploaded duration {recording['durationSeconds']} != 5"
        )
        assert recording["mimeType"] == "audio/webm", context
        assert len(recording_requests) == 1, context
        request = recording_requests[0]
        assert request["headers"].get("authorization") == (
            f"Bearer {entry['flow']['accessToken']}"
        ), context
        assert request["headers"].get("x-session-key") == entry["sessionKey"], context
        assert "multipart/form-data" in request["headers"].get("content-type", ""), context
        assert entry["finalPath"] == f"/consultations/{consultation_id}", (
            f"{context} final path {entry['finalPath']!r}"
        )
        assert consultation_status == "processing", (
            f"{context} consultation status {consultation_status!r} != 'processing'"
        )
        assert len(recordings) == 1 and recordings[0]["status"] == "accepted", context
    elif name == "live_no_speech":
        assert "record:no_speech" in entry["states"], f"{context} states {entry['states']}"
        assert len(entry["recordingResponses"]) == 1, context
        upload = entry["recordingResponses"][0]
        assert upload["status"] == 201, context
        recording = upload["body"]["recording"]
        assert recording["status"] == "rejected", context
        assert recording["rejectionReason"] == "no_speech", context
        assert recording["mimeType"] == "audio/webm", context
        assert any(
            "No audible speech" in alert for alert in entry["alertTexts"]
        ), f"{context} alerts {entry['alertTexts']}"
        assert entry["finalPath"] == RECORD_ROUTE, context
        assert consultation_status == "consent_pending", (
            f"{context} consultation status {consultation_status!r}"
        )
        assert len(recordings) == 1 and recordings[0]["status"] == "rejected", context
    elif name == "upload_accepted":
        assert len(entry["recordingResponses"]) == 1, (
            f"{context} recording responses {entry['recordingResponses']}; "
            f"console {entry['consoleErrors']}"
        )
        upload = entry["recordingResponses"][0]
        assert upload["status"] == 201, f"{context} upload status {upload['status']}"
        recording = upload["body"]["recording"]
        assert recording["status"] == "accepted", context
        assert recording["durationSeconds"] == 4, (
            f"{context} uploaded duration {recording['durationSeconds']} != 4"
        )
        assert recording["mimeType"] == "audio/wav", context
        assert len(recording_requests) == 1, context
        request = recording_requests[0]
        assert request["headers"].get("authorization") == (
            f"Bearer {entry['flow']['accessToken']}"
        ), context
        assert request["headers"].get("x-session-key") == entry["sessionKey"], context
        assert "multipart/form-data" in request["headers"].get("content-type", ""), context
        assert entry["finalPath"] == f"/consultations/{consultation_id}", context
        assert consultation_status == "processing", (
            f"{context} consultation status {consultation_status!r}"
        )
        assert len(recordings) == 1 and recordings[0]["status"] == "accepted", context
    elif name == "upload_too_short_no_speech":
        assert entry["states"] == ["record:too_short", "record:no_speech"], (
            f"{context} states {entry['states']}"
        )
        assert len(recording_requests) == 1, (
            f"{context} too-short clip should not upload; requests {recording_requests}"
        )
        assert len(entry["recordingResponses"]) == 1, context
        upload = entry["recordingResponses"][0]
        assert upload["status"] == 201, context
        recording = upload["body"]["recording"]
        assert recording["status"] == "rejected", context
        assert recording["rejectionReason"] == "no_speech", context
        assert any(
            "No audible speech" in alert for alert in entry["alertTexts"]
        ), f"{context} alerts {entry['alertTexts']}"
        assert entry["finalPath"] == RECORD_ROUTE, context
        assert consultation_status == "consent_pending", context
        assert len(recordings) == 1 and recordings[0]["status"] == "rejected", context
    elif name == "upload_too_long":
        assert len(entry["recordingResponses"]) == 1, context
        upload = entry["recordingResponses"][0]
        assert upload["status"] == 201, context
        recording = upload["body"]["recording"]
        assert recording["status"] == "rejected", context
        assert recording["rejectionReason"] == "too_long", context
        assert recording["durationSeconds"] == 600, context
        alerts = " ".join(entry["alertTexts"])
        assert "longer than 10 minutes" in alerts and "10 minutes" in alerts, (
            f"{context} alerts {entry['alertTexts']}"
        )
        assert entry["finalPath"] == RECORD_ROUTE, context
        assert consultation_status == "consent_pending", context
        assert len(recordings) == 1 and recordings[0]["rejectionReason"] == "too_long", context
    elif name == "upload_unsupported_content":
        assert len(entry["recordingResponses"]) == 1, context
        upload = entry["recordingResponses"][0]
        assert upload["status"] == 201, context
        recording = upload["body"]["recording"]
        assert recording["status"] == "rejected", context
        assert recording["rejectionReason"] == "unsupported_format", context
        alerts = " ".join(entry["alertTexts"])
        assert "That audio format is not accepted" in alerts, (
            f"{context} alerts {entry['alertTexts']}"
        )
        assert "MP3, M4A, WAV, or WebM" in alerts, (
            f"{context} alerts {entry['alertTexts']}"
        )
        assert entry["finalPath"] == RECORD_ROUTE, context
        assert consultation_status == "consent_pending", context
        assert len(recordings) == 1 and recordings[0]["rejectionReason"] == (
            "unsupported_format"
        ), context
    elif name == "client_file_validation":
        assert recording_requests == [], (
            f"{context} invalid files must not reach the API: {recording_requests}"
        )
        assert entry["recordingResponses"] == [], context
        assert entry["states"] == [
            "record:error-unsupported-mime",
            "record:error-too-large",
        ], f"{context} states {entry['states']}"
        assert "That audio format is not accepted" in entry["unsupportedFormatsCopy"], context
        assert "MP3, M4A, WAV, or WebM" in entry["unsupportedFormatsCopy"], context
        assert "larger than 25 MB" in entry["tooLargeCopy"], context
        assert entry["finalPath"] == RECORD_ROUTE, context
        assert recordings == [], f"{context} no Recording should exist: {recordings}"
        assert consultation_status == "consent_pending", context
    elif name == "offline_upload_retry":
        assert entry["states"] == [
            "record:offline-empty",
            "record:offline-pending-upload",
        ], f"{context} states {entry['states']}"
        assert "Your recording is waiting" in entry["offlineCopy"], context
        assert "It will retry when you're back online." in entry["offlineCopy"], context
        assert entry["requestsBeforeOnline"] == 0, context
        assert len(recording_requests) == 1, context
        assert len(entry["recordingResponses"]) == 1, (
            f"{context} recording responses {entry['recordingResponses']}; "
            f"console {entry['consoleErrors']}"
        )
        upload = entry["recordingResponses"][0]
        assert upload["status"] == 201, f"{context} upload status {upload['status']}"
        assert upload["body"]["recording"]["status"] == "accepted", context
        assert entry["finalPath"] == f"/consultations/{consultation_id}", context
        assert consultation_status == "processing", context
        assert len(recordings) == 1 and recordings[0]["status"] == "accepted", context


def test_full_stack_browser_acceptance_for_feat002(
    client_url: str,
    live_server: LiveServer,
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    """Drive Consent -> Record -> live/upload flows against the live Phase 2 API."""
    del tmp_path
    completed = run_command(
        [
            "node",
            "tests/phase2/collect_record_flow.mjs",
            client_url,
            live_server.url,
        ],
        timeout=600,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Full-stack Record flow collection failed:\n{output}"
    scenarios = {
        entry["scenario"]: entry for entry in json.loads(completed.stdout)["scenarios"]
    }
    assert set(scenarios) == {
        "live_accepted",
        "live_no_speech",
        "upload_accepted",
        "upload_too_short_no_speech",
        "upload_too_long",
        "upload_unsupported_content",
        "client_file_validation",
        "offline_upload_retry",
    }
    failures: list[str] = []
    for name, entry in scenarios.items():
        try:
            _check_flow_scenario(
                name,
                entry,
                client_url=client_url,
                live_server_url=live_server.url,
                database_engine=database_engine,
            )
        except AssertionError as exc:
            failures.append(str(exc))
    assert failures == [], "\n\n".join(failures)
