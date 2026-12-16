"""Phase 3 gate acceptance: Consultation Chat rendering, full-stack FEAT-003 journeys, and NFR runs.

Anchors: FEAT-003, C-006, C-012, C-013, C-014, C-015, C-016, screen `/consultations/:consultationId`
(docs/MedClarity/screens/04-consultation-chat.md), Flow 6, NFR-001, NFR-015, NFR-018, NFR-019,
NFR-020, NFR-021, NFR-024, NFR-034, NFR-035, NFR-036, NFR-041.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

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
    """Render all nine Phase 3 Consultation Chat states at Mobile/Phablet/Tablet/Desktop.

    Judged against screen `/consultations/:consultationId` (Visual Focus: an honest transcript
    with speaker labels, timestamps, unclear markers, and playable lines), the Stitch
    Consultation Chat design (`projects/17458754848807280155`), and branding.md tokens.
    """
    screenshots = tmp_path / "chat-shots"
    completed = run_command(
        [
            "node",
            "tests/phase3/collect_chat_metrics.mjs",
            client_url,
            live_server.url,
            str(screenshots),
        ],
        timeout=480,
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
            assert entry["pageErrors"] == [], f"{context} uncaught page errors {entry['pageErrors']}"
            unexpected_console = [
                message
                for message in entry["consoleErrors"]
                if not re.fullmatch(
                    r"Failed to load resource: the server responded with a status of \d+.*",
                    message,
                )
            ]
            assert unexpected_console == [], (
                f"{context} console errors {unexpected_console}"
            )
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
                and not (state == "error" and failure["status"] == 500)
                and not (state == "expired" and failure["status"] == 410)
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
            assert entry["title"] == "Consultation · MedClarity", (
                f"{context} title {entry['title']!r}"
            )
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

            if state == "loading":
                assert entry["dataChatState"] == "loading", context
                assert entry["ariaBusy"] == "true", context
                assert any(
                    "Loading this consultation" in text_value
                    for text_value in entry["statusTexts"]
                ), f"{context} loading status {entry['statusTexts']}"
                assert alerts == [], f"{context} loading alert {alerts}"
                assert list_items == [], context
            elif state == "error":
                assert entry["dataChatState"] == "error", context
                assert any(
                    "We couldn't open this consultation" in alert for alert in alerts
                ), f"{context} error alerts {alerts}"
                assert any(
                    "Something went wrong while loading this consultation" in alert
                    for alert in alerts
                ), f"{context} error copy {alerts}"
                assert any(button["text"] == "Try again" for button in buttons), (
                    f"{context} retry button missing {buttons}"
                )
                settings = [
                    link for link in links if link["text"] == "Open Settings"
                ]
                assert settings and settings[0]["href"] == "/settings", (
                    f"{context} Settings link missing {links}"
                )
                assert list_items == [], context
            elif state == "processing":
                assert entry["dataChatState"] == "processing", context
                assert entry["ariaBusy"] == "true", context
                for snippet in (
                    "Transcribing your recording",
                    "Your explanation will appear here once the transcript is ready.",
                    "Transcribing",
                    "Building the visit summary",
                    "Writing the explanation",
                ):
                    assert snippet in full_text, f"{context} missing {snippet!r}"
                assert any(
                    "Transcription in progress" in text_value
                    for text_value in entry["statusTexts"]
                ), f"{context} status {entry['statusTexts']}"
                steps = entry["steps"]
                assert len(steps) == 3, f"{context} steps {steps}"
                assert steps[0]["ariaCurrent"] == "step", context
                motion = entry["motionRive"]
                assert motion is not None and motion["visible"] is True, (
                    f"{context} Processing motion asset missing {motion}"
                )
                assert motion["ariaLabel"] == "Recording turning into a finished explanation card"
                assert motion["rect"]["width"] >= 64 and motion["rect"]["height"] >= 64, (
                    f"{context} Processing motion frame {motion['rect']}"
                )
                pulse = entry["pulseDot"]
                assert pulse is not None, f"{context} in-progress step indicator missing"
                assert pulse["style"]["animationName"] != "none", context
                assert pulse["style"]["animationDuration"] in {"3s", "3000ms"}, (
                    f"{context} pulse duration {pulse['style']['animationDuration']}"
                )
                assert pulse["style"]["animationIterationCount"] == "infinite", context
                reduced = entry["reducedMotion"]
                assert reduced is not None, context
                assert reduced["staticVisible"] is True, (
                    f"{context} reduced-motion static frame missing {reduced}"
                )
                assert reduced["riveCount"] == 0, (
                    f"{context} reduced-motion loop still mounted {reduced}"
                )
                assert reduced["dotAnimationName"] == "none", (
                    f"{context} reduced-motion pulse still animates {reduced}"
                )
                assert alerts == [], f"{context} processing alert {alerts}"
                assert list_items == [], context
            elif state in {"transcript", "unclear", "audio_expired"}:
                assert entry["dataChatState"] == "transcript", context
                assert len(list_items) == 3, f"{context} transcript lines {list_items}"
                first = list_items[0]["text"]
                second = list_items[1]["text"]
                third = list_items[2]["text"]
                assert "Clinician" in first and "00:42" in first, (
                    f"{context} first line {first!r}"
                )
                assert "Take one tablet after breakfast." in first, context
                assert "Patient" in second and "01:08" in second, (
                    f"{context} second line {second!r}"
                )
                assert "Unclear" in second, f"{context} unclear marker missing {second!r}"
                assert "...should I take the other one at night?" in second, context
                assert "These words were not heard clearly." in second, context
                assert "Speaker unclear" in third and "01:30" in third, (
                    f"{context} third line {third!r}"
                )
                assert "No words were recognized in this part." in third, context
                assert "6 min 12 sec" in full_text, f"{context} caption missing duration"
                tab = next(
                    (
                        button
                        for button in buttons
                        if button.get("role") == "tab" and button["text"] == "Transcript"
                    ),
                    None,
                )
                assert tab is not None and tab["ariaSelected"] == "true", (
                    f"{context} Transcript tab missing {buttons}"
                )
                if state == "transcript":
                    assert entry["audioStatus"] == "idle", context
                    assert alerts == [], f"{context} unexpected alert {alerts}"
                elif state == "unclear":
                    assert entry["audioStatus"] == "playing", context
                    selected = [
                        button
                        for button in buttons
                        if "should I take the other one at night" in button["text"]
                    ]
                    assert selected and selected[0]["ariaPressed"] == "true", (
                        f"{context} unclear line not selected {selected}"
                    )
                    assert "Playing from 01:08" in full_text, f"{context} playback copy missing"
                    assert any(button.get("ariaLabel") == "Pause audio" for button in buttons)
                    assert any(
                        button.get("ariaLabel") == "Replay from 01:08" for button in buttons
                    )
                else:
                    assert entry["audioStatus"] == "expired", context
                    assert any(
                        "Audio expired. The transcript is kept for 14 days." in alert
                        for alert in alerts
                    ), f"{context} expired notice missing {alerts}"
                    assert "Take one tablet after breakfast." in full_text, context
                    assert "...should I take the other one at night?" in full_text, context
                    assert not any(
                        button.get("ariaLabel") == "Pause audio" for button in buttons
                    ), f"{context} playback control still shown after expiry"
            elif state == "offline":
                assert entry["dataChatState"] == "offline", context
                assert any("You're offline" in alert for alert in alerts), (
                    f"{context} offline banner missing {alerts}"
                )
                assert any(
                    "Connect to the internet to see your transcript and play the audio."
                    in alert
                    for alert in alerts
                ), f"{context} offline copy {alerts}"
                assert list_items == [], f"{context} transcript visible offline {list_items}"
                assert "Take one tablet after breakfast." not in full_text, context
                retry = next(
                    (button for button in buttons if button["text"] == "Try again"), None
                )
                assert retry is not None and retry["disabled"] is True, (
                    f"{context} offline retry should be disabled {retry}"
                )
            elif state == "expired":
                assert entry["dataChatState"] == "expired", context
                assert "This link has expired" in full_text, (
                    f"{context} expired heading missing in {full_text!r}"
                )
                assert (
                    "This consultation link is no longer active. Start a new consultation to "
                    "record a visit."
                ) in full_text, f"{context} expired copy missing in {full_text!r}"
                start = [link for link in links if link["text"] == "Start a consultation"]
                assert start and start[0]["href"] == "/", (
                    f"{context} Start a consultation link missing {links}"
                )
                assert list_items == [], context
                assert "Take one tablet after breakfast." not in full_text, context
            else:
                assert state == "no_usable_speech", context
                assert entry["dataChatState"] == "no_usable_speech", context
                assert "No usable speech" in full_text, (
                    f"{context} no-speech heading missing in {full_text!r}"
                )
                assert "couldn't find usable speech in this recording" in full_text, (
                    f"{context} no-speech copy missing in {full_text!r}"
                )
                for label in ("Retake recording", "Upload another file"):
                    link = next((item for item in links if item["text"] == label), None)
                    assert link is not None and link["href"] == RECORD_ROUTE, (
                        f"{context} {label} link missing {links}"
                    )
                assert list_items == [], f"{context} transcript shown after no speech"
                assert "Take one tablet after breakfast." not in full_text, context
                assert not any(button["text"] == "Ask" for button in buttons), (
                    f"{context} follow-up composer shown after no speech"
                )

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
            if state in {"transcript", "unclear", "audio_expired"}:
                assert any("Take one tablet after breakfast" in label for label in labels), (
                    f"{context} transcript line not keyboard reachable: {labels}"
                )
                assert any(
                    "should I take the other one" in label for label in labels
                ), f"{context} unclear line not keyboard reachable: {labels}"
                assert "Transcript" in labels, f"{context} transcript tab not reachable"
            if state == "error":
                assert "Try again" in labels and "Open Settings" in labels, (
                    f"{context} error actions not keyboard reachable: {labels}"
                )
            if state == "expired":
                assert "Start a consultation" in labels, (
                    f"{context} start action not keyboard reachable: {labels}"
                )
            if state == "no_usable_speech":
                assert "Retake recording" in labels and "Upload another file" in labels, (
                    f"{context} replacement actions not keyboard reachable: {labels}"
                )
            if state == "unclear":
                assert "Pause audio" in labels, (
                    f"{context} pause control not keyboard reachable: {labels}"
                )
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


def _unexpected_flow_failures(
    name: str,
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
) -> list[str]:
    failures: list[str] = []
    if entry.get("error"):
        snapshot = entry.get("snapshot") or {}
        failures.append(
            f"script error: {entry['error']} (final state={entry.get('finalState')!r}, "
            f"alerts={snapshot.get('alerts')!r}, failedResponses={entry['failedResponses']!r})"
        )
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

    expected_api_failures = {
        "provider_failure_retry": {409},
        "audio_expired": {410},
        "expired_link": {410},
        "withdrawn_consultation": {410},
    }.get(name, set())
    unexpected_failed_responses = []
    for failure in entry["failedResponses"]:
        path = failure["path"]
        if failure["origin"] != live_server_url:
            if failure["status"] == 404 and path in FUTURE_CLIENT_ROUTES:
                continue
        else:
            if failure["status"] in expected_api_failures:
                continue
        unexpected_failed_responses.append(failure)
    if unexpected_failed_responses:
        failures.append(f"unexpected failed responses: {unexpected_failed_responses}")
    return failures


def _lines(snapshot: dict[str, Any]) -> list[str]:
    return list(snapshot.get("lines") or [])


def _check_processing_offline_scenario(
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
) -> list[str]:
    context = "processing_transcript_playback_unclear_offline"
    failures = _unexpected_flow_failures(
        context, entry, client_url=client_url, live_server_url=live_server_url
    )
    if failures:
        return failures
    history = entry["stateHistory"]
    if history != ["processing", "transcript", "offline", "transcript-reloaded"]:
        failures.append(f"state history {history}")
    processing = entry["processingSnapshot"]
    if processing["state"] != "processing" or "Transcribing your recording" not in processing["text"]:
        failures.append(f"processing snapshot state={processing['state']!r}")
    transcript = entry["transcriptSnapshot"]
    lines = _lines(transcript)
    if transcript["state"] != "transcript" or len(lines) != 4:
        failures.append(f"transcript snapshot state={transcript['state']} lines={lines}")
    else:
        expected_snippets = [
            ("Clinician", "00:01", "Take one tablet after breakfast."),
            (
                "Patient",
                "00:03",
                "Unclear",
            ),
            ("Speaker unclear", "00:06", "Both of us spoke together."),
            ("Patient", "00:07", "No words were recognized in this part."),
        ]
        for index, snippets in enumerate(expected_snippets):
            for snippet in snippets:
                if snippet not in lines[index]:
                    failures.append(f"line {index} missing {snippet!r}: {lines[index]!r}")
        if "should I take the other one at night" not in lines[1]:
            failures.append(f"unclear raw words missing: {lines[1]!r}")
        if "These words were not heard clearly." not in lines[1]:
            failures.append(f"unclear note missing: {lines[1]!r}")
        if "6 min 12 sec" not in transcript["text"] and "8 sec" not in transcript["text"]:
            failures.append("consultation caption duration missing")
    unclear = entry["unclearSnapshot"]
    audio = unclear.get("audio") or {}
    if unclear["state"] != "transcript" or unclear["audioStatus"] != "playing":
        failures.append(
            f"unclear selected state={unclear['state']} audioStatus={unclear['audioStatus']}"
        )
    if "Playing from 00:03" not in unclear["text"]:
        failures.append("unclear playback status not shown")
    if "These words were not heard clearly." not in unclear["text"]:
        failures.append("unclear note lost after playback selection")
    if not str(audio.get("src", "")).startswith("blob:"):
        failures.append(f"audio src not a blob URL: {audio.get('src')!r}")
    if audio.get("currentTime") != 3.5:
        failures.append(f"audio did not seek to line startSeconds 3.5: {audio.get('currentTime')}")
    if audio.get("playCalls", 0) < 1:
        failures.append("audio play was not called after tapping the line")
    paused = entry["pausedSnapshot"]
    if paused["audioStatus"] != "paused" or "Paused at 00:03" not in paused["text"]:
        failures.append(f"paused state audioStatus={paused['audioStatus']}")
    offline = entry["offlineSnapshot"]
    if offline["state"] != "offline":
        failures.append(f"offline state {offline['state']!r}")
    if "You're offline" not in offline["text"]:
        failures.append("offline banner missing")
    if _lines(offline):
        failures.append("transcript still rendered offline")
    if "Take one tablet after breakfast." in offline["text"]:
        failures.append("transcript content visible offline")
    reloaded = entry["reloadedSnapshot"]
    if reloaded["state"] != "transcript" or len(_lines(reloaded)) != 4:
        failures.append(f"reloaded state={reloaded['state']} lines={_lines(reloaded)}")
    audio_requests = [
        request
        for request in entry["requests"]
        if request["method"] == "GET" and request["path"].endswith("/recording/audio")
    ]
    if len(audio_requests) != 1:
        failures.append(f"expected one C-014 audio request, got {len(audio_requests)}")
    else:
        headers = audio_requests[0]["headers"]
        if not str(headers.get("authorization", "")).startswith("Bearer "):
            failures.append("C-014 audio request missing bearer link")
        if not headers.get("x-session-key"):
            failures.append("C-014 audio request missing X-Session-Key")
    consultation_requests = [
        request
        for request in entry["requests"]
        if request["method"] == "GET"
        and re.fullmatch(r"/consultations/[^/]+", request["path"])
    ]
    if len(consultation_requests) < 2:
        failures.append(
            f"expected consultation reload after offline, got {len(consultation_requests)} GETs"
        )
    rendering_requests = [
        request
        for request in entry["requests"]
        if request["method"] == "POST"
        and request["path"].endswith("/recording")
        and request["path"] != "/consultations/start"
    ]
    if len(rendering_requests) != 1:
        failures.append(f"expected one upload POST, got {len(rendering_requests)}")
    flow = entry.get("flow") or {}
    if not flow.get("consultationId") or not flow.get("accessToken"):
        failures.append(f"stored consultation flow missing: {flow}")
    for snapshot_name in (
        "processingSnapshot",
        "transcriptSnapshot",
        "unclearSnapshot",
        "offlineSnapshot",
        "reloadedSnapshot",
    ):
        storage = str(entry.get(snapshot_name, {}).get("storage", ""))
        if "Take one tablet after breakfast." in storage or "should I take" in storage:
            failures.append(f"transcript content written to browser storage in {snapshot_name}")
    return failures


def _check_no_speech_scenario(
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
    database_engine: Engine,
) -> list[str]:
    context = "no_usable_speech_retake_replacement"
    failures = _unexpected_flow_failures(
        context, entry, client_url=client_url, live_server_url=live_server_url
    )
    if failures:
        return failures
    no_speech = entry["noSpeechSnapshot"]
    if no_speech["state"] != "no_usable_speech":
        failures.append(f"no-speech state {no_speech['state']!r}")
    if "No usable speech" not in no_speech["text"]:
        failures.append("No usable speech notice missing")
    if "couldn't find usable speech in this recording" not in no_speech["text"]:
        failures.append("no-speech explanation missing")
    if _lines(no_speech):
        failures.append("transcript rendered for no-usable-speech recording")
    if "Take one tablet after breakfast." in no_speech["text"]:
        failures.append("transcript text visible for no-usable-speech recording")
    link_map = {link["text"]: link["href"] for link in no_speech["links"]}
    for label in ("Retake recording", "Upload another file"):
        if link_map.get(label) != RECORD_ROUTE:
            failures.append(f"{label} link href {link_map.get(label)!r} != {RECORD_ROUTE}")
    before = entry.get("flowBeforeRetake") or {}
    after = entry.get("flow") or {}
    if before != after:
        failures.append(f"flow changed after replacement: {before} -> {after}")
    replacement = entry["replacementSnapshot"]
    if replacement["state"] != "transcript":
        failures.append(f"replacement final state {replacement['state']!r}")
    if len(_lines(replacement)) != 4:
        failures.append(f"replacement transcript lines {_lines(replacement)}")
    if "Take one tablet after breakfast." not in replacement["text"]:
        failures.append("replacement transcript text missing")
    recordings = [
        request
        for request in entry["requests"]
        if request["method"] == "POST"
        and request["path"].endswith("/recording")
        and request["path"] != "/consultations/start"
    ]
    if len(recordings) != 2:
        failures.append(f"expected two recording uploads, got {len(recordings)}")
    flow = entry.get("flow") or {}
    consultation_id = flow.get("consultationId")
    if consultation_id:
        with database_engine.connect() as connection:
            recording_rows = [
                dict(row)
                for row in connection.execute(
                    text(
                        'SELECT id, status, "rejectionReason" FROM recordings '
                        'WHERE "consultationId" = :cid'
                    ),
                    {"cid": consultation_id},
                ).mappings()
            ]
            segment_count = connection.execute(
                text(
                    'SELECT count(*) FROM transcript_segments WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).scalar_one()
            job_row = dict(
                connection.execute(
                    text(
                        'SELECT status, attempts, outcome FROM transcription_jobs '
                        'WHERE "consultationId" = :cid'
                    ),
                    {"cid": consultation_id},
                )
                .mappings()
                .one()
            )
        if len(recording_rows) != 1 or recording_rows[0]["status"] != "transcribed":
            failures.append(f"DB replacement recording rows {recording_rows}")
        if segment_count != 4:
            failures.append(f"DB replacement segment count {segment_count}")
        if job_row["status"] != "completed" or job_row["outcome"] != "transcribed":
            failures.append(f"DB replacement job row {job_row}")
    return failures


def _check_provider_failure_scenario(
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
    database_engine: Engine,
) -> list[str]:
    context = "provider_failure_retry"
    failures = _unexpected_flow_failures(
        context, entry, client_url=client_url, live_server_url=live_server_url
    )
    if failures:
        return failures
    if entry["uploadStatus"] != 201:
        failures.append(f"upload status {entry['uploadStatus']}")
    failed_read = entry.get("failedRead") or {}
    if failed_read.get("status") != 409:
        failures.append(f"pre-retry transcript status {failed_read.get('status')}")
    unavailable = entry["unavailableSnapshot"]
    if unavailable["state"] != "transcript_unavailable":
        failures.append(f"unavailable state {unavailable['state']!r}")
    for snippet in (
        "Transcript unavailable",
        "No explanation is made until the transcript is ready.",
        "Retry transcription",
    ):
        if snippet not in unavailable["text"]:
            failures.append(f"unavailable snapshot missing {snippet!r}")
    retry_requests = [
        request
        for request in entry["requests"]
        if request["method"] == "POST"
        and request["path"].endswith("/transcription/retry")
    ]
    if len(retry_requests) != 1:
        failures.append(f"expected one retry POST, got {len(retry_requests)}")
    else:
        headers = retry_requests[0]["headers"]
        if not headers.get("authorization") or not headers.get("x-session-key"):
            failures.append("retry request missing bearer/session credentials")
    final = entry["snapshot"]
    if final["state"] != "transcript" or len(_lines(final)) != 4:
        failures.append(f"final state={final['state']} lines={_lines(final)}")
    if "transcript_unavailable" not in entry["stateHistory"]:
        failures.append(f"state history {entry['stateHistory']}")
    flow = entry.get("flow") or {}
    if flow.get("consultationId"):
        with database_engine.connect() as connection:
            job = dict(
                connection.execute(
                    text(
                        'SELECT status, attempts, outcome FROM transcription_jobs '
                        'WHERE "consultationId" = :cid'
                    ),
                    {"cid": flow["consultationId"]},
                )
                .mappings()
                .one()
            )
            segment_count = connection.execute(
                text(
                    'SELECT count(*) FROM transcript_segments WHERE "consultationId" = :cid'
                ),
                {"cid": flow["consultationId"]},
            ).scalar_one()
        if job["status"] != "completed" or job["outcome"] != "transcribed":
            failures.append(f"DB job after retry {job}")
        if job["attempts"] != 1:
            failures.append(f"DB job attempts after retry reset {job['attempts']} != 1")
        if segment_count != 4:
            failures.append(f"DB segment count after retry {segment_count}")
    return failures


def _check_audio_expired_scenario(
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
) -> list[str]:
    context = "audio_expired"
    failures = _unexpected_flow_failures(
        context, entry, client_url=client_url, live_server_url=live_server_url
    )
    if failures:
        return failures
    snapshot = entry["expiredSnapshot"]
    if snapshot["state"] != "transcript" or snapshot["audioStatus"] != "expired":
        failures.append(f"state={snapshot['state']} audioStatus={snapshot['audioStatus']}")
    if "Audio expired. The transcript is kept for 14 days." not in snapshot["text"]:
        failures.append("exact audio-expired notice missing")
    if "Take one tablet after breakfast." not in snapshot["text"]:
        failures.append("transcript text hidden after audio expiry")
    if len(_lines(snapshot)) != 4:
        failures.append(f"transcript lines {_lines(snapshot)}")
    if any(button.get("ariaLabel") == "Pause audio" for button in snapshot["buttons"]):
        failures.append("Pause control shown after audio expiry")
    audio_requests = [
        request for request in entry["requests"] if request["path"].endswith("/recording/audio")
    ]
    if len(audio_requests) != 1:
        failures.append(f"expected one audio request, got {len(audio_requests)}")
    if not any(
        failure["status"] == 410 and failure["path"].endswith("/recording/audio")
        for failure in entry["failedResponses"]
    ):
        failures.append("C-014 410 not observed")
    return failures


def _check_offline_scenario(
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
) -> list[str]:
    context = "offline_transcript"
    failures = _unexpected_flow_failures(
        context, entry, client_url=client_url, live_server_url=live_server_url
    )
    if failures:
        return failures
    if entry["stateHistory"] != ["transcript", "offline", "transcript-reloaded"]:
        failures.append(f"state history {entry['stateHistory']}")
    offline = entry["offlineSnapshot"]
    if offline["state"] != "offline" or "You're offline" not in offline["text"]:
        failures.append(f"offline snapshot state={offline['state']!r}")
    if _lines(offline) or "Take one tablet after breakfast." in offline["text"]:
        failures.append("transcript content still shown offline")
    reloaded = entry["reloadedSnapshot"]
    if reloaded["state"] != "transcript" or len(_lines(reloaded)) != 4:
        failures.append(f"reloaded state={reloaded['state']} lines={_lines(reloaded)}")
    consultation_gets = [
        request
        for request in entry["requests"]
        if request["method"] == "GET"
        and re.fullmatch(r"/consultations/[^/]+", request["path"])
    ]
    if len(consultation_gets) < 2:
        failures.append(
            f"expected C-006 reload after online, got {len(consultation_gets)} GETs"
        )
    return failures


def _check_expired_or_withdrawn(
    name: str,
    entry: dict[str, Any],
    *,
    client_url: str,
    live_server_url: str,
) -> list[str]:
    failures = _unexpected_flow_failures(
        name, entry, client_url=client_url, live_server_url=live_server_url
    )
    if failures:
        return failures
    snapshot = entry["snapshot"]
    if snapshot["state"] != "expired":
        failures.append(f"state {snapshot['state']!r} != expired")
    if "This link has expired" not in snapshot["text"]:
        failures.append("expired notice missing")
    if "This consultation link is no longer active." not in snapshot["text"]:
        failures.append("expired explanation missing")
    link_map = {link["text"]: link["href"] for link in snapshot["links"]}
    if link_map.get("Start a consultation") != "/":
        failures.append(f"Start a consultation link {link_map.get('Start a consultation')!r}")
    if _lines(snapshot) or "Take one tablet after breakfast." in snapshot["text"]:
        failures.append("transcript content shown for expired/withdrawn link")
    if not any(
        failure["status"] == 410 and re.fullmatch(r"/consultations/[^/]+", failure["path"])
        for failure in entry["failedResponses"]
    ):
        failures.append("410 consultation response not observed")
    if name == "withdrawn_consultation" and entry.get("revokedStatus") != 200:
        failures.append(f"revoke status {entry.get('revokedStatus')}")
    return failures


def test_full_stack_browser_acceptance_for_feat003(
    client_url: str,
    live_server: LiveServer,
    control_server: Any,
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    """Drive Consent -> Record -> Consultation Chat against the live Phase 3 stack."""
    screenshots = tmp_path / "flow-shots"
    completed = run_command(
        [
            "node",
            "tests/phase3/collect_chat_flow.mjs",
            client_url,
            live_server.url,
            control_server.url,
            str(screenshots),
        ],
        timeout=720,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Full-stack Consultation Chat flow failed:\n{output}"
    scenarios = {
        entry["scenario"]: entry for entry in json.loads(completed.stdout)["scenarios"]
    }
    expected = {
        "processing_transcript_playback_unclear_offline",
        "no_usable_speech_retake_replacement",
        "provider_failure_retry",
        "audio_expired",
        "offline_transcript",
        "expired_link",
        "withdrawn_consultation",
    }
    assert set(scenarios) == expected, (
        f"missing scenarios {sorted(expected - set(scenarios))}; "
        f"unexpected {sorted(set(scenarios) - expected)}"
    )
    failures: list[str] = []
    checks = {
        "processing_transcript_playback_unclear_offline": (
            lambda entry: _check_processing_offline_scenario(
                entry, client_url=client_url, live_server_url=live_server.url
            )
        ),
        "no_usable_speech_retake_replacement": (
            lambda entry: _check_no_speech_scenario(
                entry,
                client_url=client_url,
                live_server_url=live_server.url,
                database_engine=database_engine,
            )
        ),
        "provider_failure_retry": (
            lambda entry: _check_provider_failure_scenario(
                entry,
                client_url=client_url,
                live_server_url=live_server.url,
                database_engine=database_engine,
            )
        ),
        "audio_expired": (
            lambda entry: _check_audio_expired_scenario(
                entry, client_url=client_url, live_server_url=live_server.url
            )
        ),
        "offline_transcript": (
            lambda entry: _check_offline_scenario(
                entry, client_url=client_url, live_server_url=live_server.url
            )
        ),
        "expired_link": (
            lambda entry: _check_expired_or_withdrawn(
                "expired_link",
                entry,
                client_url=client_url,
                live_server_url=live_server.url,
            )
        ),
        "withdrawn_consultation": (
            lambda entry: _check_expired_or_withdrawn(
                "withdrawn_consultation",
                entry,
                client_url=client_url,
                live_server_url=live_server.url,
            )
        ),
    }
    for name, entry in scenarios.items():
        scenario_failures = checks[name](entry)
        if scenario_failures:
            failures.append(f"[{name}]\n" + "\n".join(f"- {item}" for item in scenario_failures))
    assert failures == [], "Full-stack FEAT-003 browser failures:\n\n".join(failures)


def test_nfr024_harness_and_nfr041_cost_ceiling() -> None:
    """Run the pinned NFR-024 evaluation fixture and verify the NFR-041 monthly ceiling."""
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
dataset = load_dataset(root / "fixtures/datasets/nfr-024.json")
provider = load_recorded_provider(
    root / "fixtures/providers/recorded_responses.json", manifest, dataset.dataset_id
)
report = run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.0)
over_budget = run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.01)
result = report.result
print(json.dumps({
    "run_id": report.run_id,
    "manifest_fingerprint": report.manifest.fingerprint,
    "dataset_id": report.dataset.dataset_id,
    "nfr_id": result.nfr_id,
    "feature_id": result.feature_id,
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
    "cost_per_unit_usd": result.cost_per_unit_usd,
    "cost_ceiling_per_unit_usd": result.cost_ceiling_per_unit_usd,
    "cost_unit": result.cost_unit,
    "cost_passed": result.cost_passed,
    "monthly_cost_usd": report.monthly_cost_usd,
    "monthly_budget_usd": report.monthly_budget_usd,
    "monthly_budget_passed": report.monthly_budget_passed,
    "summary": render_summary(report),
    "over_budget": {
        "monthly_cost_usd": over_budget.monthly_cost_usd,
        "monthly_budget_passed": over_budget.monthly_budget_passed,
        "passed": over_budget.passed,
        "quality_passed": over_budget.result.passed,
    },
}))
"""
    completed = run_command(
        ["uv", "run", "--directory", "eval", "python", "-c", script],
        timeout=120,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"NFR-024 evaluation harness run failed:\n{output}"
    report = json.loads(completed.stdout)
    assert report["nfr_id"] == "NFR-024"
    assert report["feature_id"] == "FEAT-003"
    assert report["dataset_id"] == "nfr-024-synthetic-v1"
    assert report["manifest_fingerprint"] == (
        "2a285e289fd1c838d851ca6123a9046eae62e9adba5fe9b5a812e986402b4c0a"
    )
    assert report["metric_name"] == "word_error_rate"
    assert report["threshold"] == {
        "comparator": "<=",
        "value": 0.15,
        "unit": "rate",
    }
    assert abs(report["metric_value"] - 3 / 27) < 1e-9, report
    assert report["metric_value"] <= 0.15
    assert report["sample_size"] == 3
    assert abs(report["pass_rate"] - 1 / 3) < 1e-9
    assert report["quality_passed"] is True
    assert report["passed"] is True
    assert [case["case_id"] for case in report["failing_cases"]] == [
        "nfr024-c1",
        "nfr024-c3",
    ]
    assert abs(report["total_cost_usd"] - 0.014) < 1e-9
    assert abs(report["cost_per_unit_usd"] - (0.014 / 3.5)) < 1e-9
    assert report["cost_per_unit_usd"] <= report["cost_ceiling_per_unit_usd"]
    assert report["cost_passed"] is True
    assert report["cost_unit"] == "audio_minute"
    assert report["monthly_budget_usd"] == 10.0
    assert report["monthly_budget_passed"] is True
    assert report["over_budget"]["monthly_budget_passed"] is False
    assert report["over_budget"]["passed"] is False
    assert report["over_budget"]["quality_passed"] is True
    summary = report["summary"]
    for snippet in (
        "NFR-024 FEAT-003: word_error_rate",
        "Sample size: 3",
        "Pass rate: 0.3333",
        "Failing cases:",
        "nfr024-c1",
        "nfr024-c3",
        "Cost: $0.004000 per audio_minute",
        "Monthly cost: $10.00",
    ):
        assert snippet in summary, f"evaluation summary missing {snippet!r}:\n{summary}"
