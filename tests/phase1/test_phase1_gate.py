"""Phase 1 gate acceptance: Consent screen rendering and full-stack FEAT-001 journeys (issue #25).

Anchors: FEAT-001, C-004, C-008, C-009, C-010, screen `/consultations/new/consent`
(docs/MedClarity/screens/02-consent.md), NFR-015, NFR-021, NFR-032, NFR-034, NFR-038.
"""

from __future__ import annotations

import json
from pathlib import Path

from conftest import LiveServer, run_command
from sqlalchemy import text
from sqlalchemy.engine import Engine

STATES = (
    "loading",
    "empty",
    "awaiting_patient",
    "awaiting_clinician",
    "approved",
    "declined",
    "error",
    "offline",
)
TARGETS = {
    "mobile": {
        "viewport": (390, 844),
        "h1_size": "22px",
        "h2_size": "18px",
        "main_width": 390,
        "padding": "24px",
        "min_target": 44,
    },
    "phablet": {
        "viewport": (440, 900),
        "h1_size": "24px",
        "h2_size": "19px",
        "main_width": 440,
        "padding": "16px",
        "min_target": 44,
    },
    "tablet": {
        "viewport": (768, 1024),
        "h1_size": "26px",
        "h2_size": "20px",
        "main_width": 720,
        "padding": "24px",
        "min_target": 44,
    },
    "desktop": {
        "viewport": (1280, 900),
        "h1_size": "30px",
        "h2_size": "22px",
        "main_width": 720,
        "padding": "32px",
        "min_target": 36,
    },
}
FUTURE_PRODUCT_ROUTES = {"/consultations", "/settings", "/consultations/new/record"}

SUMMARY_SNIPPETS = (
    "What is recorded:",
    "Only the spoken consultation (up to 10 minutes)",
    "Who can see it:",
    "Clinicians and clinics do not receive a copy.",
    "Retention & deletion:",
    "Audio is kept for 24 hours and the transcript for 14 days.",
    "deletion finishes within 24 hours.",
    "Right to decline:",
    "Your clinician can say no at any time, and no recording will start.",
    "Play consent summary for clinician",
)
SCRIPT_SNIPPETS = (
    "What you can say to your doctor",
    "Doctor, may I record our visit with MedClarity",
    "Only I can see it, I can delete it anytime, and you can say no.",
)
CHECKBOX_LABEL = "I agree to record this consultation for my own understanding."
APPROVE_LABEL = "Clinician approves recording"
DECLINE_LABEL = "Clinician declines"


def _by_text(items: list[dict[str, object]], text: str) -> dict[str, object] | None:
    for item in items:
        value = item.get("text") or item.get("ariaLabel")
        if value == text:
            return item
    return None


def _focusable_targets(result: dict[str, object]) -> list[tuple[str, dict[str, float]]]:
    targets: list[tuple[str, dict[str, float]]] = []
    for button in result["buttons"]:
        if button["visible"]:
            targets.append((f"button:{button['text']}", button["targetRect"]))
    for link in [*result["mainLinks"], *result["headerLinks"]]:
        if link["visible"]:
            label = link.get("ariaLabel") or link.get("text") or "link"
            targets.append((f"link:{label}", link["targetRect"]))
    checkbox = result.get("checkbox")
    if checkbox and checkbox["visible"]:
        targets.append(("checkbox", checkbox["targetRect"]))
    for index, radio in enumerate(result["radios"]):
        if radio["visible"]:
            targets.append((f"radio:{index}", radio["targetRect"]))
    return targets


def test_consent_screen_renders_every_declared_state_at_every_device_class(
    client_url: str,
    live_server: LiveServer,
    tmp_path: Path,
) -> None:
    """Render all eight Consent states at Mobile/Phablet/Tablet/Desktop and judge the result."""
    screenshots = tmp_path / "consent-shots"
    completed = run_command(
        [
            "node",
            "tests/phase1/collect_consent_metrics.mjs",
            client_url,
            live_server.url,
            str(screenshots),
        ],
        timeout=420,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Consent render collection failed:\n{output}"
    payload = json.loads(completed.stdout)
    results = payload["results"]
    expected_keys = {(target, state) for target in TARGETS for state in STATES}
    actual_keys = {(entry["target"], entry["requestedState"]) for entry in results}
    assert actual_keys == expected_keys, (
        f"Missing rendered states/targets: {sorted(expected_keys - actual_keys)}; "
        f"unexpected: {sorted(actual_keys - expected_keys)}"
    )
    assert len(results) == len(expected_keys) == 32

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
                    (failure["status"] == 404 and failure["path"] in FUTURE_PRODUCT_ROUTES)
                    or (
                        state == "error"
                        and failure["status"] == 500
                        and failure["path"].endswith("/consent/patient")
                    )
                )
            ]
            assert unexpected_failed == [], f"{context} failed resources: {unexpected_failed}"

            assert entry["htmlLang"] == "en-NG", context
            assert entry["htmlDir"] == "ltr", context
            assert entry["title"] == "Consent · MedClarity", (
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
            assert h1["text"] == "Consent before recording", context
            assert h1["style"]["fontSize"] == target["h1_size"], (
                f"{context} h1 size {h1['style']['fontSize']} != {target['h1_size']}"
            )
            assert "Noto Sans Display" in h1["style"]["fontFamily"], context
            assert h1["style"]["fontWeight"] == "700", context
            assert h1["style"]["color"] == "rgb(6, 43, 40)", context

            assert entry["contrastViolations"] == [], (
                f"{context} contrast failures: {entry['contrastViolations']}"
            )

            if state == "loading":
                assert entry["ariaBusy"] == "true", f"{context} should be aria-busy"
                assert "Loading consent" in entry["srOnlyTexts"], (
                    f"{context} missing Loading consent announcement"
                )
                assert entry["buttons"] == [], f"{context} loading has actionable buttons"
                assert entry["mainLinks"] == [], f"{context} loading has links in main"
                assert entry["checkbox"] is None, f"{context} loading has a checkbox"
                assert entry["radios"] == [], f"{context} loading has radios"
                assert entry["scriptRect"] is None, f"{context} loading shows the full summary"
                assert entry["confirmationRect"] is None, f"{context} loading shows actions"
            else:
                assert entry["ariaBusy"] != "true", f"{context} should not be busy"
                assert entry["scriptRect"] is not None, f"{context} missing consent script"
                assert entry["titleSectionRect"]["top"] < entry["scriptRect"]["top"], (
                    f"{context} summary must own the first view before the script"
                )
                assert entry["summaryCardRect"] is not None
                assert entry["summaryHeading"] is not None, f"{context} missing summary heading"
                assert entry["summaryHeading"]["text"] == "What happens with this recording"
                assert entry["summaryHeading"]["style"]["fontSize"] == target["h2_size"], (
                    f"{context} summary h2 size "
                    f"{entry['summaryHeading']['style']['fontSize']} != {target['h2_size']}"
                )
                assert "Noto Sans Display" in entry["summaryHeading"]["style"]["fontFamily"]
                assert entry["summaryHeading"]["style"]["fontWeight"] == "600"
                for snippet in SUMMARY_SNIPPETS:
                    assert snippet in entry["summaryText"], (
                        f"{context} summary missing {snippet!r}"
                    )
                for snippet in SCRIPT_SNIPPETS:
                    assert snippet in entry["scriptText"], (
                        f"{context} script missing {snippet!r}"
                    )

                play = entry["playButton"]
                assert play is not None, f"{context} missing Play consent summary control"
                assert play["text"] == "Play consent summary for clinician"
                assert play["ariaPressed"] == "false"
                assert play["disabled"] is False
                assert entry["spokenBeforeTap"] == 0, f"{context} autoplay occurred"
                assert play["targetRect"]["height"] >= target["min_target"], (
                    f"{context} play target height {play['targetRect']['height']}"
                )

                buttons = entry["buttons"]
                approve = _by_text(buttons, APPROVE_LABEL)
                decline = _by_text(buttons, DECLINE_LABEL)
                back_link = _by_text(entry["mainLinks"], "Back to Welcome")
                checkbox = entry["checkbox"]

                if state in {"empty", "awaiting_patient"}:
                    assert entry["confirmationRect"] is not None, context
                    assert entry["confirmationRect"]["top"] > entry["scriptRect"]["top"]
                    assert checkbox is not None, f"{context} missing patient checkbox"
                    assert checkbox["visible"] is True
                    assert checkbox["disabled"] is False, f"{context} checkbox must be enabled"
                    assert checkbox["checked"] is False
                    assert checkbox["labelText"] == CHECKBOX_LABEL
                    assert approve is not None and approve["disabled"] is True, (
                        f"{context} approve must be disabled before patient consent"
                    )
                    assert decline is not None and decline["disabled"] is True, (
                        f"{context} decline must be disabled before patient consent"
                    )
                    assert len(entry["radios"]) == 2
                    assert all(radio["disabled"] for radio in entry["radios"]), (
                        f"{context} method radios must be disabled before patient consent"
                    )
                    assert back_link is not None and back_link["href"] == "/", (
                        f"{context} Back to Welcome missing"
                    )
                elif state == "awaiting_clinician":
                    assert entry["confirmationRect"] is not None, context
                    assert checkbox is not None, f"{context} missing patient checkbox"
                    assert checkbox["checked"] is True
                    assert checkbox["disabled"] is True
                    assert approve is not None and approve["disabled"] is False, (
                        f"{context} approve must be enabled after patient consent"
                    )
                    assert decline is not None and decline["disabled"] is False, (
                        f"{context} decline must be enabled after patient consent"
                    )
                    radios = entry["radios"]
                    assert len(radios) == 2
                    assert all(radio["disabled"] is False for radio in radios), (
                        f"{context} method radios must be enabled for the clinician"
                    )
                    assert "screen" in (radios[0]["labelText"] or "")
                    assert "out loud" in (radios[1]["labelText"] or "")
                    assert back_link is not None and back_link["href"] == "/"
                elif state == "approved":
                    assert entry["confirmationRect"] is None
                    assert checkbox is None
                    assert approve is None and decline is None
                    assert any(
                        "Both parties approved. Opening the recorder…" in text
                        for text in entry["statusTexts"]
                    ), f"{context} approved confirmation missing: {entry['statusTexts']}"
                    clinician_calls = [
                        call for call in entry["calls"] if call["path"].endswith("/consent/clinician")
                    ]
                    assert len(clinician_calls) == 1
                    assert clinician_calls[0]["body"] == {
                        "approved": True,
                        "method": "screen",
                    }
                    assert not any("/recording" in call["path"] for call in entry["calls"]), (
                        f"{context} recording started before approval completed"
                    )
                elif state == "declined":
                    assert entry["confirmationRect"] is None
                    assert checkbox is None
                    assert approve is None and decline is None
                    alert = entry["alert"]
                    assert alert is not None, f"{context} missing declined notice"
                    assert "Recording is blocked because the clinician declined." in alert["text"]
                    assert "No audio was recorded." in alert["text"]
                    return_link = _by_text(entry["mainLinks"], "Return to Welcome")
                    assert return_link is not None and return_link["href"] == "/", (
                        f"{context} Return to Welcome missing"
                    )
                    assert not any("/recording" in call["path"] for call in entry["calls"])
                elif state in {"error", "offline"}:
                    alert = entry["alert"]
                    assert alert is not None, f"{context} missing failure banner"
                    expected_kind = "offline" if state == "offline" else "error"
                    assert alert["failureKind"] == expected_kind
                    expected_copy = (
                        "You're offline. Consent can't be saved until you're back online. "
                        "Nothing is recording."
                        if state == "offline"
                        else "We couldn't save your consent. Nothing was recorded. Try again."
                    )
                    assert expected_copy in alert["text"], (
                        f"{context} banner copy {alert['text']!r} lacks {expected_copy!r}"
                    )
                    retry = _by_text(buttons, "Try again")
                    assert retry is not None and retry["disabled"] is False, (
                        f"{context} missing enabled Try again"
                    )
                    assert checkbox is not None and checkbox["disabled"] is True
                    assert approve is not None and approve["disabled"] is True
                    assert decline is not None and decline["disabled"] is True
                    assert all(radio["disabled"] for radio in entry["radios"])
                    assert back_link is not None and back_link["href"] == "/"
                    assert not any("/recording" in call["path"] for call in entry["calls"])

                for label, rect in _focusable_targets(entry):
                    assert rect["width"] >= target["min_target"] - 0.5, (
                        f"{context} {label} target width {rect['width']} "
                        f"< {target['min_target']}"
                    )
                    assert rect["height"] >= target["min_target"] - 0.5, (
                        f"{context} {label} target height {rect['height']} "
                        f"< {target['min_target']}"
                    )

                if state in {"empty", "awaiting_clinician"}:
                    focus_sequence = entry["focusSequence"]
                    assert focus_sequence, f"{context} keyboard focus produced no stops"
                    keys = [stop["key"] for stop in focus_sequence]
                    assert any(stop["href"] == "#main-content" for stop in focus_sequence), (
                        f"{context} skip link not reachable: {keys}"
                    )
                    assert any(stop["label"] == "MedClarity home" for stop in focus_sequence)
                    assert any(stop["label"] == "Play consent summary for clinician"
                               for stop in focus_sequence)
                    if state == "empty":
                        assert any(stop["type"] == "checkbox" for stop in focus_sequence), (
                            f"{context} patient checkbox not keyboard-reachable: {keys}"
                        )
                        assert not any(stop["label"] in {APPROVE_LABEL, DECLINE_LABEL}
                                       for stop in focus_sequence), (
                            f"{context} disabled clinician controls were focusable"
                        )
                    else:
                        assert any(stop["type"] == "radio" for stop in focus_sequence), (
                            f"{context} clinician method radio not keyboard-reachable: {keys}"
                        )
                        assert any(stop["label"] == APPROVE_LABEL for stop in focus_sequence)
                        assert any(stop["label"] == DECLINE_LABEL for stop in focus_sequence)
                    for stop in focus_sequence:
                        assert stop["outlineStyle"] == "solid", (
                            f"{context} {stop['label']} focus outline style "
                            f"{stop['outlineStyle']}"
                        )
                        assert stop["outlineWidth"] == "2px", (
                            f"{context} {stop['label']} focus outline width "
                            f"{stop['outlineWidth']}"
                        )
                        assert stop["outlineColor"] == "rgb(15, 122, 114)", (
                            f"{context} {stop['label']} focus outline color "
                            f"{stop['outlineColor']}"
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


def test_full_stack_browser_acceptance_for_feat001(
    client_url: str,
    live_server: LiveServer,
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    """Drive Consent against the live API for spoken, screen, and decline decisions."""
    del live_server
    screenshots = tmp_path / "fullstack-shots"
    completed = run_command(
        [
            "node",
            "tests/phase1/collect_fullstack_flow.mjs",
            client_url,
            str(screenshots),
        ],
        timeout=240,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Full-stack flow collection failed:\n{output}"
    scenarios = {entry["scenario"]: entry for entry in json.loads(completed.stdout)["scenarios"]}
    assert set(scenarios) == {"spoken", "screen", "decline"}

    unreachable: list[str] = []
    for name, entry in scenarios.items():
        if not entry["reachedEmpty"]:
            unreachable.append(
                f"[{name}] expected Consent Empty state from the live API; "
                f"actual state={entry['finalState']!r}, alerts={entry['declinedText']!r}, "
                f"console={entry['consoleErrors']!r}, "
                f"failedRequests={entry['failedRequests']!r}, "
                f"failedResponses={entry['failedResponses']!r}"
            )
    assert not unreachable, "\n".join(unreachable)

    for name, entry in scenarios.items():
        context = f"[fullstack {name}]"
        assert entry["reachedAwaitingClinician"] is True, (
            f"{context} did not reach Awaiting clinician: {entry}"
        )
        assert entry["reachedFinalState"] is True, (
            f"{context} did not reach final state: {entry}"
        )
        assert entry["pageErrors"] == [], f"{context} page errors: {entry['pageErrors']}"
        assert entry["flow"] is not None and entry["sessionKey"], (
            f"{context} consultation flow or browser session key was not stored"
        )
        assert not any(request["path"].endswith("/recording") for request in entry["requests"]), (
            f"{context} a recording request started during the consent flow: {entry['requests']}"
        )
        initial = entry["initialControls"]
        assert initial["checkboxEnabled"] is True
        assert initial["approveDisabled"] is True
        assert initial["declineDisabled"] is True
        for snippet in ("What is recorded:", "Retention & deletion:", "Right to decline:"):
            assert snippet in initial["summaryText"], (
                f"{context} summary missing {snippet!r}"
            )

        consent_id = entry["flow"]["consultationId"]
        with database_engine.connect() as connection:
            record = connection.execute(
                text(
                    'SELECT "id", "patientConsented", "clinicianConsented", '
                    '"clinicianConsentedAt", "declinedAt", "consentMethod", "revokedAt" '
                    'FROM consent_records WHERE "consultationId" = :cid'
                ),
                {"cid": consent_id},
            ).mappings().one()
            audit_events = connection.execute(
                text(
                    'SELECT "actorRole", action, "targetType", "targetId" '
                    'FROM audit_events WHERE "consultationId" = :cid'
                ),
                {"cid": consent_id},
            ).mappings().all()

        assert record["patientConsented"] is True, context
        if name == "decline":
            assert entry["declinedText"] is not None
            assert "Recording is blocked because the clinician declined." in entry["declinedText"]
            assert "No audio was recorded." in entry["declinedText"]
            assert entry["returnLinkHref"] == "/"
            assert entry["approveButtonCount"] == 0
            assert entry["finalUrl"].endswith("/consultations/new/consent"), (
                f"{context} decline navigated away: {entry['finalUrl']}"
            )
            assert record["clinicianConsented"] is False
            assert record["clinicianConsentedAt"] is None
            assert record["declinedAt"] is not None
            assert record["consentMethod"] == "screen"
            assert audit_events == [], f"{context} decline must not append consent_captured"
        else:
            expected_method = "mixed" if name == "spoken" else "screen"
            assert entry["confirmationText"] is not None
            assert "Both parties approved. Opening the recorder…" in entry["confirmationText"]
            assert entry["openedRecordRoute"] is True, (
                f"{context} approved state did not target /consultations/new/record: "
                f"{entry['finalUrl']}"
            )
            assert record["clinicianConsented"] is True
            assert record["clinicianConsentedAt"] is not None
            assert record["declinedAt"] is None
            assert record["consentMethod"] == expected_method, (
                f"{context} consentMethod {record['consentMethod']!r} != {expected_method!r}"
            )
            assert len(audit_events) == 1, f"{context} expected one audit event: {audit_events}"
            event = audit_events[0]
            assert event["actorRole"] == "clinician"
            assert event["action"] == "consent_captured"
            assert event["targetType"] == "consent"
            assert event["targetId"] == record["id"]
