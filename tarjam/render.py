"""Probe a video and burn subtitles into it with ffmpeg + libass."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

from . import ass
from .fonts import bundled_files, bundled_dir
from .srt import Cue


class RenderError(RuntimeError):
    pass


MP4_SAFE_AUDIO = {"aac", "mp3", "ac3", "eac3", "alac"}


@dataclass
class VideoInfo:
    width: int
    height: int
    duration: float
    fps: float
    audio_codec: Optional[str]

    @property
    def has_audio(self) -> bool:
        return self.audio_codec is not None

    @property
    def short_side(self) -> int:
        return min(self.width, self.height)


def find_binary(name: str, override: Optional[str] = None) -> str:
    if override:
        return override
    found = shutil.which(name)
    if not found:
        raise RenderError(
            "%s not found on PATH. Install ffmpeg (a build with --enable-libass)." % name
        )
    return found


def probe(video: Path, ffprobe: Optional[str] = None) -> VideoInfo:
    binary = find_binary("ffprobe", ffprobe)
    command = [
        binary,
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height,avg_frame_rate",
        "-of",
        "json",
        str(video),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RenderError("could not read %s: %s" % (video, result.stderr.strip()))
    data = json.loads(result.stdout or "{}")
    video_stream = None
    audio_codec = None
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video" and video_stream is None:
            video_stream = stream
        elif stream.get("codec_type") == "audio" and audio_codec is None:
            audio_codec = stream.get("codec_name")
    if video_stream is None:
        raise RenderError("%s has no video stream" % video)
    fps = 0.0
    rate = video_stream.get("avg_frame_rate") or "0/0"
    try:
        num, den = rate.split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    duration = 0.0
    try:
        duration = float(data.get("format", {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    return VideoInfo(
        width=int(video_stream.get("width") or 0),
        height=int(video_stream.get("height") or 0),
        duration=duration,
        fps=fps,
        audio_codec=audio_codec,
    )


def has_libass(ffmpeg: str) -> bool:
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True
        )
    except OSError:
        return False
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "ass":
            return True
    return False


def burn(
    video: Path,
    cues: Sequence[Cue],
    output: Path,
    style: ass.Style,
    info: VideoInfo,
    crf: int = 18,
    preset: str = "medium",
    keep_ass: Optional[Path] = None,
    extra_font_dirs: Sequence[Path] = (),
    ffmpeg: Optional[str] = None,
    verbose: bool = False,
) -> Path:
    """Render the cues onto the video and return the output path."""
    binary = find_binary("ffmpeg", ffmpeg)
    if not has_libass(binary):
        raise RenderError(
            "%s was built without libass, so it cannot render subtitles. "
            "Install an ffmpeg build with --enable-libass." % binary
        )

    script = ass.build(cues, info.width, info.height, style)
    if keep_ass is not None:
        keep_ass.parent.mkdir(parents=True, exist_ok=True)
        keep_ass.write_text(script, encoding="utf-8")

    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="tarjam-") as workspace:
        folder = Path(workspace)
        # Relative names inside a scratch directory keep the filter graph free
        # of escaping problems, whatever the real paths look like.
        (folder / "subs.ass").write_text(script, encoding="utf-8")
        font_folder = folder / "fonts"
        font_folder.mkdir()
        for font_file in bundled_files():
            shutil.copy(font_file, font_folder / font_file.name)
        for extra in extra_font_dirs:
            extra_path = Path(extra)
            if extra_path.is_dir():
                for font_file in extra_path.iterdir():
                    if font_file.suffix.lower() in (".ttf", ".otf", ".ttc"):
                        shutil.copy(font_file, font_folder / font_file.name)

        command: List[str] = [
            binary,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video.resolve()),
            "-vf",
            "ass=subs.ass:fontsdir=fonts",
            "-map",
            "0:v:0",
            "-sn",
        ]
        if info.has_audio:
            command += ["-map", "0:a:0"]
        command += [
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
        ]
        if info.has_audio:
            if info.audio_codec in MP4_SAFE_AUDIO:
                command += ["-c:a", "copy"]
            else:
                command += ["-c:a", "aac", "-b:a", "192k"]
        command += ["-movflags", "+faststart", str(output.resolve())]

        if verbose:
            print(" ".join(command))
        result = subprocess.run(command, cwd=workspace, capture_output=True, text=True)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise RenderError("ffmpeg failed:\n%s" % detail[-2000:])

    return output


def default_font_size(info: VideoInfo) -> int:
    """46 px on a 720 px short side, scaled to the actual frame."""
    return max(16, int(round(info.short_side * 46.0 / 720.0)))


def default_outline(size: int) -> float:
    return round(max(1.2, size * 0.083), 1)


def default_shadow(size: int) -> float:
    return round(max(0.5, size * 0.043), 1)


def default_margin(info: VideoInfo) -> int:
    return max(16, int(round(info.height * 0.05)))


def font_folder() -> Path:
    return bundled_dir()
