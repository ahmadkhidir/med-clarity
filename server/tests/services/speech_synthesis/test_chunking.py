"""Sentence-boundary chunking tests for spoken explanation parts (FEAT-008, C-021)."""

from __future__ import annotations

from app.services.speech_synthesis.chunking import (
    chunk_sentences,
    chunk_texts,
    split_sentences,
)


def test_split_sentences_keeps_decimals_and_punctuation_together() -> None:
    text = "Take 2.5 mg twice daily. Drink water! Rest well? Yes."
    assert split_sentences(text) == [
        "Take 2.5 mg twice daily.",
        "Drink water!",
        "Rest well?",
        "Yes.",
    ]


def test_split_sentences_keeps_closing_quote_with_the_sentence() -> None:
    text = 'The clinician said "go home now." Then rest.'
    assert split_sentences(text) == [
        'The clinician said "go home now."',
        "Then rest.",
    ]


def test_split_sentences_handles_missing_final_punctuation_and_whitespace() -> None:
    assert split_sentences("  First sentence.\nSecond without ending  ") == [
        "First sentence.",
        "Second without ending",
    ]
    assert split_sentences("") == []
    assert split_sentences("   ") == []


def test_chunking_groups_whole_sentences_within_the_limit() -> None:
    sentences = ["One sentence here.", "Two sentence here.", "Three sentence here."]
    parts = chunk_sentences(sentences, max_characters=40)
    assert parts == [
        "One sentence here. Two sentence here.",
        "Three sentence here.",
    ]
    for part in parts:
        for sentence in sentences:
            if sentence in part:
                assert part.count(sentence) == 1


def test_chunking_never_splits_a_long_sentence() -> None:
    long_sentence = "A" * 120 + "."
    parts = chunk_sentences(
        ["Short one.", long_sentence, "Short two."], max_characters=50
    )
    assert parts == ["Short one.", long_sentence, "Short two."]


def test_chunk_texts_flattens_statements_in_order() -> None:
    parts = chunk_texts(
        ["Condition statement. Second condition.", "Medicine statement."],
        max_characters=1000,
    )
    assert parts == [
        "Condition statement. Second condition. Medicine statement."
    ]