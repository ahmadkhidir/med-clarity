"""Translation preservation policy tests for attached dose units (FEAT-007, C-019).

Numbers, doses, and units are preserved exactly (FEAT-007, NFR-020, NFR-028):
a digit-attached unit (500mg) is a dose unit just like a spaced one (500 mg),
while unit-like letters inside unrelated words (html, mgmt) are not.
"""

from __future__ import annotations

import pytest

from app.services.translation.policy import (
    SourceStatementSnapshot,
    TranslationOutputError,
    build_translated_statements,
)


def _source(text: str) -> tuple[SourceStatementSnapshot, ...]:
    return (
        SourceStatementSnapshot(
            id="stmt-med",
            section="medicines",
            text=text,
            position=0,
            citations=(),
        ),
    )


def _draft(text: str) -> dict[str, object]:
    return {
        "schemaVersion": "explanation-translation-v1",
        "language": "yo",
        "statements": [
            {
                "sourceStatementId": "stmt-med",
                "section": "medicines",
                "position": 0,
                "text": text,
                "citations": [],
            }
        ],
    }


def _assert_dose_rejected(source_text: str, target_text: str) -> None:
    with pytest.raises(TranslationOutputError) as excinfo:
        build_translated_statements(_draft(target_text), _source(source_text), target_language="yo")
    assert excinfo.value.code == "dose_not_preserved"


def _assert_accepted(source_text: str, target_text: str) -> None:
    prepared = build_translated_statements(
        _draft(target_text), _source(source_text), target_language="yo"
    )
    assert prepared[0].text == target_text


@pytest.mark.parametrize(
    ("source_text", "target_text"),
    [
        # Attached source unit changed on the target side (the #103 defect).
        ("Take 500mg twice daily for 3 days.", "Mu 500ml lemeji lojoojumo fun ojo 3."),
        ("Take 500ml twice daily for 3 days.", "Mu 500mg lemeji lojoojumo fun ojo 3."),
        ("Give 100mcg once daily for 3 days.", "Fun 100mg lemeji lojoojumo fun ojo 3."),
        ("Give 2.5ml once daily for 3 days.", "Fun 2.5mg lemeji lojoojumo fun ojo 3."),
        ("Take 500MG twice daily for 3 days.", "Mu 500ML lemeji lojoojumo fun ojo 3."),
        # Attached on one side, spaced on the other, still a changed unit.
        ("Take 500mg twice daily for 3 days.", "Mu 500 ml lemeji lojoojumo fun ojo 3."),
        ("Take 500 mg twice daily for 3 days.", "Mu 500ml lemeji lojoojumo fun ojo 3."),
        # Spaced units keep being checked.
        (
            "Take Panadol 500 mg twice daily for 3 days.",
            "Mu Panadol 500 ml lemeji lojoojumo fun ojo 3.",
        ),
    ],
)
def test_changed_dose_unit_is_rejected(source_text: str, target_text: str) -> None:
    """FEAT-007: changing mg/mcg/ml, attached or spaced, is dose_not_preserved."""
    _assert_dose_rejected(source_text, target_text)


@pytest.mark.parametrize(
    ("source_text", "target_text"),
    [
        ("Take 500mg twice daily for 3 days.", "Mu 500mg lemeji lojoojumo fun ojo 3."),
        ("Take 500ml twice daily for 3 days.", "Mu 500ml lemeji lojoojumo fun ojo 3."),
        ("Give 100mcg once daily for 3 days.", "Fun 100mcg lemeji lojoojumo fun ojo 3."),
        ("Give 2.5ml once daily for 3 days.", "Fun 2.5ml lemeji lojoojumo fun ojo 3."),
        ("Take 500MG twice daily for 3 days.", "Mu 500mg lemeji lojoojumo fun ojo 3."),
        # Spacing around the same unit is not a dose change.
        ("Take 500mg twice daily for 3 days.", "Mu 500 mg lemeji lojoojumo fun ojo 3."),
        ("Take 500 mg twice daily for 3 days.", "Mu 500mg lemeji lojoojumo fun ojo 3."),
    ],
)
def test_preserved_dose_unit_is_accepted(source_text: str, target_text: str) -> None:
    """FEAT-007: preserving the attached unit accepts the translation (C-019)."""
    _assert_accepted(source_text, target_text)


@pytest.mark.parametrize(
    ("source_text", "target_text"),
    [
        # ml inside html, present only on the source side.
        ("Open the html page 2 times.", "Open oju-iwe naa ni igba 2."),
        # ml inside html, present only on the target side.
        ("Open the page 2 times.", "Open html page naa ni igba 2."),
        # mg at the start of mgmt, followed by a letter.
        ("Attend the mgmt meeting 2 times.", "Attend ipade naa ni igba 2."),
        # mcg at the start of a name, followed by a letter.
        ("Visit McGovern clinic 2 times.", "Visit ile-iwosan naa ni igba 2."),
    ],
)
def test_unit_letters_inside_unrelated_words_are_not_dose_units(
    source_text: str, target_text: str
) -> None:
    """Letters inside unrelated words must not produce false unit matches."""
    _assert_accepted(source_text, target_text)
