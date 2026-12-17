"""Sentence-boundary chunking for spoken explanation parts (FEAT-008, C-021).

The server sends each audio part to the synthesis provider as whole sentences only, so the
client can highlight the current part's sentences while the part plays. A sentence boundary is
a run of ``.``, ``!``, or ``?`` followed by whitespace or the end of the text; a decimal point
inside a number (``2.5 mg``) is not a boundary because it is followed by a digit.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

# One part stays within a single provider request while the client queues the next part
# (NFR-006). A single sentence longer than this still forms a part on its own: splitting a
# sentence would break the whole-sentence highlight contract.
AUDIO_PART_MAX_CHARACTERS = 1000


def split_sentences(text: str) -> list[str]:
    """Split statement text into whole sentences, preserving order and punctuation."""
    sentences: list[str] = []
    start = 0
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char in ".!?":
            end = index
            while end < length and text[end] in ".!?":
                end += 1
            # Closing quotes or brackets after the terminator belong to the sentence.
            peek = end
            while peek < length and text[peek] in "\"'\u201d\u2019)]]":
                peek += 1
            if peek >= length or text[peek].isspace():
                sentence = text[start:peek].strip()
                if sentence:
                    sentences.append(sentence)
                start = peek
                index = peek
                continue
            index = end
            continue
        index += 1
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def sentences_for_texts(texts: Iterable[str]) -> list[str]:
    """Flatten ordered statement texts into one ordered sentence list."""
    sentences: list[str] = []
    for text in texts:
        sentences.extend(split_sentences(text))
    return sentences


def chunk_sentences(
    sentences: Sequence[str],
    *,
    max_characters: int = AUDIO_PART_MAX_CHARACTERS,
) -> list[str]:
    """Group whole sentences greedily into parts of at most ``max_characters`` characters.

    A sentence longer than the limit forms a part on its own rather than being split.
    """
    parts: list[str] = []
    current = ""
    for sentence in sentences:
        if not sentence:
            continue
        if not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= max_characters:
            current = f"{current} {sentence}"
        else:
            parts.append(current)
            current = sentence
    if current:
        parts.append(current)
    return parts


def chunk_texts(
    texts: Iterable[str],
    *,
    max_characters: int = AUDIO_PART_MAX_CHARACTERS,
) -> list[str]:
    """Chunk ordered statement texts into spoken parts at sentence boundaries."""
    return chunk_sentences(
        sentences_for_texts(texts), max_characters=max_characters
    )