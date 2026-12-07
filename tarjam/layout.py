"""Arabic caption layout: reflow, line breaking, bidi guard, timing.

The rules here are the ones Arabic subtitling guides agree on, and the ones
that matter on a phone screen:

* two lines at most
* about 37-42 characters per line
* about 15-17 characters per second of reading speed
* punctuation that belongs to Arabic (، ؛ ؟) instead of the Latin forms
* a right-to-left paragraph guard, so a line that starts with a Latin name or a
  number still lays out right-to-left
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .srt import Cue

RLM = "\u200f"  # right-to-left mark

_ARABIC_RANGES = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

_TAG = re.compile(r"<[^>]*>")
_ASS_TAG = re.compile(r"\{\\[^}]*\}")
_WS = re.compile(r"[ \t\u00a0]+")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([،؛؟!.,:])")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?؟…])\s+")

STRONG_END = ".!?؟…"
CLAUSE_END = "،؛,:"

WESTERN_DIGITS = "0123456789"
ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"

# A word in Latin script: a brand, a name, a URL. Two of these in a row are
# treated as one unit so "App Store" is never split across two lines.
_LATIN_WORD = re.compile(r"^[A-Za-z][A-Za-z0-9'’&.\-]*$")


def has_arabic(text: str) -> bool:
    for char in text:
        code = ord(char)
        for low, high in _ARABIC_RANGES:
            if low <= code <= high:
                return True
    return False


def clean_text(text: str) -> str:
    """Strip markup, collapse whitespace, glue punctuation to its word."""
    text = text.replace("\u200b", "")
    text = _TAG.sub("", text)
    text = _ASS_TAG.sub("", text)
    text = _WS.sub(" ", text)
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    return text.strip()


def apply_arabic_punctuation(text: str) -> str:
    """Turn Latin , ; ? that follow Arabic into ، ؛ ؟."""
    text = re.sub(r"(?<=[\u0600-\u06FF]),(?=\s|$)", "،", text)
    text = re.sub(r"(?<=[\u0600-\u06FF]);(?=\s|$)", "؛", text)
    text = re.sub(r"(?<=[\u0600-\u06FF])\?(?=\s|$)", "؟", text)
    return text


def convert_digits(text: str, mode: str = "asis") -> str:
    if mode == "arabic":
        return text.translate(str.maketrans(WESTERN_DIGITS, ARABIC_INDIC))
    if mode == "western":
        return text.translate(str.maketrans(ARABIC_INDIC, WESTERN_DIGITS))
    return text


def tokenize(text: str) -> List[str]:
    """Split into break-safe units: a run of Latin words stays together."""
    atoms: List[str] = []
    for word in text.split():
        if (
            atoms
            and _LATIN_WORD.match(word)
            and _LATIN_WORD.match(atoms[-1].rsplit(" ", 1)[-1])
        ):
            atoms[-1] = atoms[-1] + " " + word
        else:
            atoms.append(word)
    return atoms

def wrap_lines(text: str, max_chars: int, max_lines: int = 2) -> List[str]:
    """Break one caption chunk into at most ``max_lines`` balanced lines."""
    words = tokenize(text)
    if not words:
        return []
    if max_lines <= 1 or len(text) <= max_chars:
        return [text]

    best: Optional[Tuple[float, int]] = None
    for split in range(1, len(words)):
        first = " ".join(words[:split])
        second = " ".join(words[split:])
        if len(first) > max_chars or len(second) > max_chars:
            continue
        score = float(abs(len(first) - len(second)))
        tail = words[split - 1][-1:]
        if tail in STRONG_END:
            score -= 8.0
        elif tail in CLAUSE_END:
            score -= 4.0
        if len(second) < max(8, max_chars // 4):
            score += 6.0  # avoid a lonely word on the second line
        if best is None or score < best[0]:
            best = (score, split)

    if best is not None:
        split = best[1]
        return [" ".join(words[:split]), " ".join(words[split:])]

    # Nothing fits inside the limit (very long word, or a limit that is too
    # tight). Fall back to a greedy fill; the caller reports the overflow.
    lines: List[str] = []
    current = ""
    for word in words:
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= max_chars:
            current = current + " " + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def split_chunks(text: str, limit: int) -> List[str]:
    """Split text into pieces that each fit ``limit`` characters."""
    if len(text) <= limit:
        return [text]
    chunks: List[str] = []
    current = ""
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_by_words(sentence, limit))
        elif not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= limit:
            current = current + " " + sentence
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    return chunks


def _split_by_words(text: str, limit: int) -> List[str]:
    chunks: List[str] = []
    current = ""
    for word in tokenize(text):
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= limit:
            current = current + " " + word
        else:
            chunks.append(current)
            current = word
    if current:
        chunks.append(current)
    return chunks


@dataclass
class LayoutOptions:
    max_chars: int = 42
    max_lines: int = 2
    max_cps: float = 17.0
    min_duration: float = 1.0
    max_duration: float = 7.0
    min_gap: float = 0.08
    arabic_punctuation: bool = True
    digits: str = "asis"


def _allocate(
    start: float,
    end: float,
    chunks: Sequence[str],
    options: LayoutOptions,
    hard_end: Optional[float],
) -> List[Tuple[float, float, str]]:
    """Give each chunk a slice of the cue window, at a readable speed."""
    weights = [max(1, len(chunk)) for chunk in chunks]
    total_weight = float(sum(weights))
    span = max(0.0, end - start)
    durations = [span * weight / total_weight for weight in weights]
    durations = [
        max(duration, len(chunk) / options.max_cps, options.min_duration)
        for duration, chunk in zip(durations, chunks)
    ]
    need = sum(durations) + options.min_gap * (len(chunks) - 1)
    room = None if hard_end is None else max(0.0, hard_end - start)
    if need > span:
        if room is not None and room >= need:
            span = need
        else:
            limit = room if room is not None else span
            if need > 0 and limit > 0:
                scale = limit / need
                durations = [max(duration * scale, 0.6) for duration in durations]
            need = sum(durations) + options.min_gap * (len(chunks) - 1)

    placed: List[Tuple[float, float, str]] = []
    cursor = start
    for chunk, duration in zip(chunks, durations):
        cue_end = cursor + duration
        if hard_end is not None and cue_end > hard_end:
            cue_end = hard_end
        if cue_end - cursor < 0.05:
            cue_end = cursor + 0.05
        placed.append((cursor, cue_end, chunk))
        cursor = cue_end + options.min_gap
    return placed


def reflow(
    cues: Sequence[Cue], options: Optional[LayoutOptions] = None
) -> Tuple[List[Cue], List[str]]:
    """Apply the Arabic caption rules to a whole file.

    Returns the rewritten cues plus human readable warnings for anything that
    could not be fixed automatically.
    """
    options = options or LayoutOptions()
    limit = options.max_chars * options.max_lines
    output: List[Cue] = []
    warnings: List[str] = []

    for position, cue in enumerate(cues):
        text = clean_text(" ".join(cue.lines))
        if not text:
            continue
        arabic = has_arabic(text)
        if arabic and options.arabic_punctuation:
            text = apply_arabic_punctuation(text)
        text = convert_digits(text, options.digits)

        chunks = split_chunks(text, limit)
        next_start = cues[position + 1].start if position + 1 < len(cues) else None
        hard_end = None if next_start is None else next_start - options.min_gap
        placed = _allocate(cue.start, cue.end, chunks, options, hard_end)

        if len(chunks) == 1 and cue.duration > options.max_duration:
            warnings.append(
                "cue %d: %.1fs on screen, longer than %.0fs; consider splitting it"
                % (cue.index, cue.duration, options.max_duration)
            )

        for start, end, chunk in placed:
            lines = wrap_lines(chunk, options.max_chars, options.max_lines)
            if len(lines) > options.max_lines:
                warnings.append(
                    "cue %d: text needs %d lines at %d characters, tighten the wording"
                    % (cue.index, len(lines), options.max_chars)
                )
            output.append(Cue(len(output) + 1, round(start, 3), round(end, 3), lines))

    return output, warnings
