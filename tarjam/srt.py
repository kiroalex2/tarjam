"""Minimal, forgiving SRT reader and writer.

Only the standard library is used: no external subtitle package to install.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

_TIMESTAMP = re.compile(r"(?P<h>\d{1,3}):(?P<m>\d{1,2}):(?P<s>\d{1,2})[,.](?P<f>\d{1,3})")


@dataclass
class Cue:
    """One subtitle event. ``lines`` holds the text already split into lines."""

    index: int
    start: float
    end: float
    lines: List[str]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def duration(self) -> float:
        return self.end - self.start

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "Cue(%d, %.3f-%.3f, %r)" % (self.index, self.start, self.end, self.text)


def _parse_timestamp(value: str) -> Optional[float]:
    match = _TIMESTAMP.search(value)
    if not match:
        return None
    hours = int(match.group("h"))
    minutes = int(match.group("m"))
    seconds = int(match.group("s"))
    frac = match.group("f")
    millis = int(frac.ljust(3, "0")[:3])
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def format_timestamp(seconds: float) -> str:
    """Format seconds as SRT's ``HH:MM:SS,mmm``."""
    if seconds < 0:
        seconds = 0.0
    total = int(round(seconds * 1000))
    hours, total = divmod(total, 3600 * 1000)
    minutes, total = divmod(total, 60 * 1000)
    secs, millis = divmod(total, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def parse(data: str) -> List[Cue]:
    """Parse SRT text. Tolerates BOM, CRLF, missing indices and dot decimals."""
    text = data.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    cues: List[Cue] = []
    for block in re.split(r"\n\s*\n", text.strip()):
        rows = [row for row in block.split("\n") if row.strip()]
        if not rows:
            continue
        if "-->" not in rows[0] and len(rows) > 1 and "-->" in rows[1]:
            rows = rows[1:]  # drop the sequence number
        if "-->" not in rows[0]:
            continue
        left, _, right = rows[0].partition("-->")
        start = _parse_timestamp(left)
        end = _parse_timestamp(right)
        if start is None or end is None:
            continue
        if end <= start:
            end = start + 1.0
        body = rows[1:] or [""]
        cues.append(Cue(len(cues) + 1, start, end, body))
    return cues


def dumps(cues: Sequence[Cue]) -> str:
    """Render cues back to SRT text."""
    blocks: List[str] = []
    for number, cue in enumerate(cues, 1):
        lines = cue.lines or [""]
        blocks.append(
            "%d\n%s --> %s\n%s\n"
            % (number, format_timestamp(cue.start), format_timestamp(cue.end), "\n".join(lines))
        )
    return "\n".join(blocks)


def load(path: str | Path) -> List[Cue]:
    return parse(Path(path).read_text(encoding="utf-8-sig"))


def save(path: str | Path, cues: Sequence[Cue]) -> None:
    target = Path(path)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dumps(cues), encoding="utf-8")
