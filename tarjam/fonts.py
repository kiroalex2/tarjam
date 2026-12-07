"""Locate the bundled Arabic font."""

from __future__ import annotations

from pathlib import Path
from typing import List


class FontError(RuntimeError):
    pass


def bundled_dir() -> Path:
    return Path(__file__).resolve().parent / "fonts"


def bundled_files() -> List[Path]:
    folder = bundled_dir()
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.suffix.lower() in (".ttf", ".otf"))


def require_bundled() -> Path:
    files = bundled_files()
    if not files:
        raise FontError(
            "the bundled Arabic font is missing from %s; reinstall tarjam" % bundled_dir()
        )
    return bundled_dir()
