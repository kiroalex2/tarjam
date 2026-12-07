"""Mixed Arabic/Latin lines and the Unicode bidi algorithm.

A line like ``التطبيق موجود على App Store`` has two runs: an Arabic run and a
Latin run. A renderer that runs the Unicode bidi algorithm puts the first run
at the right and the Latin run at the left, which is how the line is meant to
read. Some ffmpeg builds ship a libass compiled without fribidi, and then the
runs come out in logical order, left to right, so an Arabic reader sees the
sentence backwards.

``to_visual`` produces the visual order for that kind of renderer: it reverses
the order of the runs but leaves the characters inside each run alone, so
Arabic still shapes right to left. ``detect`` asks the local ffmpeg which kind
of build it is, once per process, by rendering a two word probe and comparing
how much ink lands on each half of the frame.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

RTL_RANGES = (
    (0x0590, 0x05FF),  # Hebrew
    (0x0600, 0x06FF),  # Arabic
    (0x0700, 0x074F),  # Syriac
    (0x0750, 0x077F),  # Arabic supplement
    (0x08A0, 0x08FF),  # Arabic extended-A
    (0xFB1D, 0xFB4F),  # Hebrew presentation forms
    (0xFB50, 0xFDFF),  # Arabic presentation forms-A
    (0xFE70, 0xFEFF),  # Arabic presentation forms-B
)

_CACHE: dict = {}


def char_class(char: str) -> str:
    """``R`` for right to left letters, ``L`` for everything readable else."""
    code = ord(char)
    for low, high in RTL_RANGES:
        if low <= code <= high:
            return "R"
    if char.isalpha() or char.isdigit():
        return "L"
    return "N"


def _runs(text: str) -> List[Tuple[str, str]]:
    raw: List[Tuple[str, str]] = []
    for char in text:
        kind = char_class(char)
        if raw and raw[-1][0] == kind:
            raw[-1] = (kind, raw[-1][1] + char)
        else:
            raw.append((kind, char))
    # A neutral stretch between two runs of the same class joins them, so
    # "App Store" stays one unit and its space is never reordered.
    for position, (kind, chunk) in enumerate(raw):
        if kind != "N":
            continue
        before = raw[position - 1][0] if position > 0 else None
        after = raw[position + 1][0] if position + 1 < len(raw) else None
        if before is not None and before == after:
            raw[position] = (before, chunk)
    merged: List[Tuple[str, str]] = []
    for kind, chunk in raw:
        if merged and merged[-1][0] == kind:
            merged[-1] = (kind, merged[-1][1] + chunk)
        else:
            merged.append((kind, chunk))
    return merged


def has_mixed_direction(text: str) -> bool:
    kinds = {kind for kind, _ in _runs(text)}
    return "R" in kinds and "L" in kinds


def to_visual(text: str) -> str:
    """Reverse the order of the runs, keeping each run's characters in order."""
    if not has_mixed_direction(text):
        return text
    runs = _runs(text)
    visual = "".join(chunk for _, chunk in reversed(runs))
    return visual.strip()


PROBE_TEXT = "لا WWWWWWWWWWWW"


def _probe_script(width: int, height: int) -> str:
    return (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: %d\n"
        "PlayResY: %d\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour,"
        " BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle,"
        " BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Probe,Almarai,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
        "-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.00,0:00:01.00,Probe,,0,0,0,,%s\n" % (width, height, height // 2, PROBE_TEXT)
    )


def _luma(binary: str, image: Path, crop: str) -> Optional[float]:
    command = [
        binary,
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "movie=%s,crop=%s,signalstats" % (image.as_posix(), crop),
        "-show_entries",
        "frame_tags=lavfi.signalstats.YAVG",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            return float(line.split("\n")[0])
        except ValueError:
            continue
    return None


def detect(ffmpeg: str, ffprobe: str, fonts_dir: Path, size: int = 60) -> Optional[bool]:
    """True when the renderer runs its own bidi, False when it does not.

    Renders ``لا WWWWWWWWWWWW`` centred on a black frame. With bidi the wide
    Latin run sits on the left; without it the runs keep their logical order
    and the wide run sits on the right. The brighter half of the frame is the
    one holding the wide run.
    """
    key = (ffmpeg, str(fonts_dir), size)
    if key in _CACHE:
        return _CACHE[key]
    width, height = 800, size * 2
    with tempfile.TemporaryDirectory(prefix="tarjam-probe-") as workspace:
        folder = Path(workspace)
        (folder / "probe.ass").write_text(_probe_script(width, height), encoding="utf-8")
        image = folder / "probe.png"
        command = [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=%dx%d:d=1" % (width, height),
            "-vf",
            "ass=probe.ass:fontsdir=%s" % fonts_dir.resolve().as_posix(),
            "-frames:v",
            "1",
            str(image),
        ]
        result = subprocess.run(command, cwd=workspace, capture_output=True, text=True)
        if result.returncode != 0 or not image.exists():
            _CACHE[key] = None
            return None
        half = width // 2
        left = _luma(ffprobe, image, "%d:%d:0:0" % (half, height))
        right = _luma(ffprobe, image, "%d:%d:%d:0" % (half, height, half))
    if left is None or right is None or (left + right) < 1.0:
        _CACHE[key] = None
        return None
    verdict = left > right * 1.15
    _CACHE[key] = verdict
    return verdict
