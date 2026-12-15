"""Phase 0 gate acceptance tests for MedClarity (issue #9).

These tests exercise the shipped Phase 0 foundation from the outside: the live FastAPI boot and
C-001 health contract, the production Next.js build and boot, the rendered foundation shell at
all four declared device classes (NFR-034), the contract index/freeze state, and the foundational
asset ledger including the Rive project.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import urllib.error
import urllib.request

import pytest
from conftest import REPO_ROOT, run_command

CONTRACT_PATHS = REPO_ROOT / ".contracts" / "api" / "paths"
CONTRACT_INDEX = REPO_ROOT / ".contracts" / "README.md"
ASSETS_LEDGER = REPO_ROOT / ".assets" / "ASSETS.md"

BRAND_MARK_ROUTES = {
    "favicon.ico": "image/x-icon",
    "icon-180.png": "image/png",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "master.svg": "image/svg+xml",
    "dark.svg": "image/svg+xml",
}

TARGET_EXPECTATIONS = {
    "mobile": {
        "display_size": "28px",
        "screen_margin": "24px",
        "labels_visible": False,
        "min_target": 44,
        "header_centered": False,
    },
    "phablet": {
        "display_size": "30px",
        "screen_margin": "16px",
        "labels_visible": True,
        "min_target": 44,
        "header_centered": False,
    },
    "tablet": {
        "display_size": "34px",
        "screen_margin": "24px",
        "labels_visible": True,
        "min_target": 44,
        "header_centered": True,
    },
    "desktop": {
        "display_size": "40px",
        "screen_margin": "32px",
        "labels_visible": True,
        "min_target": 36,
        "header_centered": True,
    },
}

# Routes that arrive in Phase 1; Next link prefetch may legitimately receive 404 until then.
FUTURE_PRODUCT_ROUTES = {"/consultations", "/settings"}


def test_contract_index_matches_frozen_contract_files() -> None:
    """C-001 through C-027 exist on disk, are frozen, and have one index row each."""
    files = sorted(CONTRACT_PATHS.glob("C-*.yaml"))
    assert len(files) == 27
    index = CONTRACT_INDEX.read_text(encoding="utf-8")
    index_rows = [
        line for line in index.splitlines() if re.match(r"^\|\s*C-\d{3}\s*\|", line)
    ]
    assert len(index_rows) == 27

    for path in files:
        text = path.read_text(encoding="utf-8")
        contract_id = re.search(r"x-contract-id:\s*(C-\d{3})", text)
        assert contract_id is not None, f"{path.name} missing x-contract-id"
        assert contract_id.group(1) == path.name[:5]
        assert re.search(r"x-contract-status:\s*frozen\b", text), (
            f"{path.name} is not frozen"
        )
        assert f"(api/paths/{path.name})" in index, f"{path.name} missing from contract index"

    c001 = (CONTRACT_PATHS / "C-001-health.yaml").read_text(encoding="utf-8")
    assert "operationId: getHealth" in c001
    openapi = (REPO_ROOT / ".contracts" / "api" / "openapi.yaml").read_text(
        encoding="utf-8"
    )
    assert "  /health:\n    $ref: './paths/C-001-health.yaml'" in openapi


def test_contract_lint_passes() -> None:
    """The frozen OpenAPI document passes the contract profile lint."""
    completed = run_command(
        [
            "pnpm",
            "--package=@redocly/cli",
            "dlx",
            "redocly",
            "lint",
            ".contracts/api/openapi.yaml",
        ],
        timeout=240,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, output
    assert "valid" in output.lower() or "woohoo" in output.lower(), output


def test_server_boot_health_conforms_to_c001(server_url: str) -> None:
    """A live uvicorn boot returns the exact C-001 200 payload."""
    request = urllib.request.Request(f"{server_url}/health", headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
        assert response.headers.get_content_type() == "application/json"
        payload = json.loads(response.read().decode("utf-8"))

    assert payload == {"status": "ok"}
    assert list(payload) == ["status"]


def test_client_boot_serves_brand_mark_ledger_slots(client_url: str) -> None:
    """The production client serves every brand-mark ledger slot and rejects unknown slots."""
    for filename, expected_type in BRAND_MARK_ROUTES.items():
        with urllib.request.urlopen(
            f"{client_url}/brand-mark/{filename}", timeout=10
        ) as response:
            assert response.status == 200, filename
            assert response.headers.get_content_type() == expected_type, filename
            assert len(response.read()) > 0, filename

    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(f"{client_url}/brand-mark/not-a-slot.png", timeout=10)
    assert exc_info.value.code == 404


def test_foundation_shell_renders_and_holds_at_every_device_class(client_url: str) -> None:
    """Render the shell at Mobile/Phablet/Tablet/Desktop and verify layout, tokens, and focus."""
    completed = run_command(
        ["node", "tests/phase0/collect_shell_metrics.mjs", client_url],
        timeout=120,
    )
    assert completed.returncode == 0, (
        f"Rendered shell collection failed.\nstdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}"
    )
    payload = json.loads(completed.stdout)
    targets = payload["targets"]
    assert [target["target"] for target in targets] == list(TARGET_EXPECTATIONS)

    for target in targets:
        name = target["target"]
        expected = TARGET_EXPECTATIONS[name]
        context = f"{name} ({target['viewport']['width']}x{target['viewport']['height']})"

        assert target["status"] == 200, context
        assert target["pageErrors"] == [], f"{context}: uncaught page errors"
        unexpected_failures = [
            failure
            for failure in target["failedResponses"]
            if not (
                failure["status"] == 404 and failure["path"] in FUTURE_PRODUCT_ROUTES
            )
        ]
        assert unexpected_failures == [], f"{context}: failed resources {unexpected_failures}"

        assert target["htmlLang"] == "en-NG", context
        assert target["htmlDir"] == "ltr", context
        assert target["title"] == "MedClarity", context
        assert target["bannerVisible"] is True, context
        assert target["skipLinkHref"] == "#main-content", context

        assert target["scrollWidth"] <= target["innerWidth"], (
            f"{context}: horizontal overflow {target['scrollWidth']} > {target['innerWidth']}"
        )

        assert target["homeLink"] is not None, context
        assert target["homeLink"]["href"] == "/", context
        assert target["homeLink"]["ariaLabel"] == "MedClarity home", context
        assert target["homeLink"]["rect"]["height"] >= expected["min_target"], context

        nav_links = target["navLinks"]
        assert [(link["href"], link["ariaLabel"]) for link in nav_links] == [
            ("/consultations", "History"),
            ("/settings", "Settings"),
        ], context
        for link in nav_links:
            minimum = expected["min_target"]
            assert link["rect"]["height"] >= minimum, (
                f"{context}: {link['ariaLabel']} touch target height "
                f"{link['rect']['height']} < {minimum}"
            )
            assert link["rect"]["width"] >= minimum, (
                f"{context}: {link['ariaLabel']} touch target width "
                f"{link['rect']['width']} < {minimum}"
            )
            if expected["labels_visible"]:
                assert link["labelDisplay"] != "none", (
                    f"{context}: {link['ariaLabel']} label should be visible"
                )
            else:
                assert link["labelDisplay"] == "none", (
                    f"{context}: {link['ariaLabel']} label should be hidden on Mobile"
                )

        heading = target["h1"]
        assert heading is not None, context
        assert heading["text"] == "Know what your doctor said.", context
        assert heading["fontSize"] == expected["display_size"], context
        assert "Noto Sans Display" in heading["fontFamily"], context
        assert heading["color"] == "rgb(24, 34, 32)", context

        assert target["mainPaddingLeft"] == expected["screen_margin"], context
        assert target["mainPaddingRight"] == expected["screen_margin"], context
        assert target["markRect"]["width"] == 48, context
        assert target["markRect"]["height"] == 48, context
        assert target["bodyBackground"] == "rgb(245, 250, 249)", context
        assert target["bodyColor"] == "rgb(24, 34, 32)", context
        assert "Noto Sans" in target["bodyFontFamily"], context
        assert target["bannerBorder"] == "rgb(213, 226, 223)", context
        assert target["bannerBorderWidth"] == "1px", context

        header_inner = target["headerInner"]
        assert header_inner is not None, context
        assert header_inner["maxWidth"] == "720px", context
        if expected["header_centered"]:
            rect = header_inner["rect"]
            assert abs(rect["width"] - 720) <= 0.5, (
                f"{context}: header inner width {rect['width']} should be 720"
            )
            center_offset = abs(
                (rect["x"] + rect["width"] / 2) - target["viewport"]["width"] / 2
            )
            assert center_offset <= 1.0, (
                f"{context}: header inner is not centered (offset {center_offset})"
            )

        theme_colors = {
            (entry["media"], entry["content"]) for entry in target["themeColors"]
        }
        assert theme_colors == {
            ("(prefers-color-scheme: light)", "#0A4A45"),
            ("(prefers-color-scheme: dark)", "#9FE3D9"),
        }, context

        icon_paths = {entry["pathname"] for entry in target["iconLinks"]}
        assert icon_paths == {
            "/brand-mark/favicon.ico",
            "/brand-mark/icon-180.png",
            "/brand-mark/icon-192.png",
            "/brand-mark/icon-512.png",
            "/brand-mark/master.svg",
        }, context

        skip_focus = target["skipLinkFocus"]
        assert skip_focus is not None, context
        assert skip_focus["href"] == "#main-content", context
        assert skip_focus["width"] > 0 and skip_focus["height"] > 0, context
        assert skip_focus["outlineStyle"] == "solid", context
        assert skip_focus["outlineWidth"] == "2px", context
        assert skip_focus["outlineColor"] == "rgb(15, 122, 114)", context
        assert skip_focus["outlineOffset"] == "2px", context

        home_focus = target["homeFocus"]
        assert home_focus is not None, context
        assert home_focus["href"] == "/", context
        assert home_focus["outlineStyle"] == "solid", context
        assert home_focus["outlineWidth"] == "2px", context
        assert home_focus["outlineColor"] == "rgb(15, 122, 114)", context
        assert home_focus["outlineOffset"] == "2px", context


def test_token_audit_reports_no_inline_design_values() -> None:
    """Run the client token audit against the foundation shell."""
    completed = run_command(
        ["pnpm", "--dir", "client", "exec", "vitest", "run", "theme/token-audit.test.ts"],
        timeout=120,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, output
    assert "token audit" in output.lower() or "passed" in output.lower(), output


def _ledger_slots() -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for line in ASSETS_LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|") or line.startswith("|---"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and cells[0] not in {"Slot", ""}:
            rows.append((cells[0], cells[1], cells[2]))
    return rows


def test_asset_ledger_slots_exist_and_are_valid_files() -> None:
    """Every foundational asset slot is marked Done, exists, and carries its declared format."""
    rows = _ledger_slots()
    assert rows, "ASSETS.md has no slot rows"
    assert len(rows) >= 9

    assets_root = REPO_ROOT / ".assets"
    for slot, relative_file, status in rows:
        assert status == "Done", f"{slot} ({relative_file}) status is {status!r}"
        asset_path = assets_root / relative_file
        assert asset_path.is_file(), f"{slot} missing file {relative_file}"
        assert asset_path.stat().st_size > 0, f"{slot} file {relative_file} is empty"

    expected_svgs = {
        "brand-mark/master.svg": "0 0 128 128",
        "brand-mark/dark.svg": "0 0 128 128",
        "first-visit-illustration/master.svg": "0 0 320 160",
        "empty-history-illustration/master.svg": "0 0 280 140",
    }
    for relative_file, view_box in expected_svgs.items():
        source = (assets_root / relative_file).read_text(encoding="utf-8")
        assert "<svg" in source, relative_file
        assert f'viewBox="{view_box}"' in source, relative_file

    for filename, expected_size in {
        "icon-180.png": 180,
        "icon-192.png": 192,
        "icon-512.png": 512,
    }.items():
        data = (assets_root / "brand-mark" / filename).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", filename
        width, height = struct.unpack(">II", data[16:24])
        assert (width, height) == (expected_size, expected_size), filename

    ico = (assets_root / "brand-mark" / "favicon.ico").read_bytes()
    assert ico[:4] == b"\x00\x00\x01\x00", "favicon.ico is not an ICO file"
    riv = (assets_root / "processing-motion" / "master.riv").read_bytes()
    assert riv[:4] == b"RIVE", "master.riv does not have a Rive header"


def test_rive_project_verifies_cleanly() -> None:
    """The Rive CLI verifies the processing-motion source project with no errors."""
    rive = shutil.which("rive")
    assert rive is not None, "Rive CLI is required to verify the processing-motion project"
    project_dir = REPO_ROOT / ".assets" / "processing-motion" / "rive"
    assert (project_dir / "rive.yaml").is_file()
    assert (project_dir / "scene.rml").is_file()

    completed = run_command([rive, str(project_dir), "--verify"], timeout=120)
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, output
    assert "verified" in output.lower(), output
    assert "0 errors" in output.lower(), output
