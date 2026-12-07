"""Command line interface."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__, ass, bidi, layout, render, srt, translate
from .fonts import FontError
from .srt import Cue

PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow")


def _layout_options(args: argparse.Namespace) -> layout.LayoutOptions:
    return layout.LayoutOptions(
        max_chars=args.max_chars,
        max_lines=args.max_lines,
        max_cps=args.max_cps,
        min_duration=args.min_duration,
        max_duration=args.max_duration,
        min_gap=args.min_gap,
        arabic_punctuation=not args.no_arabic_punctuation,
        digits=args.digits,
    )


def _add_layout_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("caption rules")
    group.add_argument("--max-chars", type=int, default=42, help="characters per line (default: 42)")
    group.add_argument("--max-lines", type=int, default=2, help="lines per caption (default: 2)")
    group.add_argument("--max-cps", type=float, default=17.0, help="characters per second (default: 17)")
    group.add_argument("--min-duration", type=float, default=1.0, help="shortest caption in seconds (default: 1.0)")
    group.add_argument("--max-duration", type=float, default=7.0, help="longest caption before a warning (default: 7.0)")
    group.add_argument("--min-gap", type=float, default=0.08, help="gap between captions in seconds (default: 0.08)")
    group.add_argument("--no-arabic-punctuation", action="store_true", help="keep Latin , ; ? instead of ، ؛ ؟")
    group.add_argument(
        "--digits",
        choices=("asis", "arabic", "western"),
        default="asis",
        help="digit style: leave as written, or force ٠١٢ / 012 (default: asis)",
    )


def _add_translate_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("translation")
    group.add_argument(
        "--provider",
        choices=("mymemory", "openai", "ollama"),
        default="mymemory",
        help="translation backend (default: mymemory, free and keyless)",
    )
    group.add_argument("--source-lang", default="en", help="source language code (default: en)")
    group.add_argument("--target-lang", default="ar", help="target language code (default: ar)")
    group.add_argument("--model", help="model name for openai/ollama providers")
    group.add_argument("--base-url", help="OpenAI compatible base URL")
    group.add_argument("--api-key", help="API key (or set TARJAM_API_KEY / OPENAI_API_KEY)")
    group.add_argument("--glossary", help="file of 'term = translation' lines to keep wording consistent")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tarjam",
        description="Burn Arabic subtitles into video with correct right-to-left text.",
    )
    parser.add_argument("--version", action="version", version="tarjam %s" % __version__)
    subparsers = parser.add_subparsers(dest="command")

    burn = subparsers.add_parser("burn", help="burn a subtitle file into a video")
    burn.add_argument("video", help="input video")
    burn.add_argument("subtitles", help="input .srt file")
    burn.add_argument("-o", "--output", help="output video (default: <video>.ar.mp4)")
    burn.add_argument("--font", default="Almarai", help="font family name (default: Almarai)")
    burn.add_argument("--font-size", type=int, help="font size in pixels (default: scaled to the frame)")
    burn.add_argument("--no-bold", action="store_true", help="use the regular weight")
    burn.add_argument("--color", default="white", help="text colour (default: white)")
    burn.add_argument("--outline-color", default="black", help="outline colour (default: black)")
    burn.add_argument("--outline", type=float, help="outline width in pixels")
    burn.add_argument("--shadow", type=float, help="shadow offset in pixels")
    burn.add_argument("--blur", type=float, default=0.0, help="soften the outline edge (default: 0)")
    burn.add_argument("--position", choices=("bottom", "top"), default="bottom", help="where captions sit")
    burn.add_argument("--margin-v", type=int, help="distance from the edge in pixels")
    burn.add_argument("--font-dir", action="append", default=[], help="extra folder of fonts to load")
    burn.add_argument("--crf", type=int, default=18, help="x264 quality, lower is better (default: 18)")
    burn.add_argument("--preset", choices=PRESETS, default="medium", help="x264 speed preset")
    burn.add_argument("--keep-ass", help="also write the generated .ass script here")
    burn.add_argument("--translate", action="store_true", help="translate the subtitles first, then burn")
    burn.add_argument("--save-translation", help="when translating, also save the Arabic .srt here")
    burn.add_argument(
        "--bidi",
        choices=("auto", "on", "off"),
        default="auto",
        help="mixed Arabic/Latin line order: auto checks the local renderer (default)",
    )
    burn.add_argument("--dry-run", action="store_true", help="prepare captions and stop before rendering")
    burn.add_argument("--verbose", action="store_true", help="print the ffmpeg command")
    _add_layout_arguments(burn)
    _add_translate_arguments(burn)

    check = subparsers.add_parser("check", help="report caption problems without rendering")
    check.add_argument("subtitles", help="input .srt file")
    check.add_argument("--quiet", action="store_true", help="print nothing, only set the exit code")
    _add_layout_arguments(check)

    translate_parser = subparsers.add_parser("translate", help="translate a subtitle file, keeping the timings")
    translate_parser.add_argument("subtitles", help="input .srt file")
    translate_parser.add_argument("-o", "--output", help="output .srt (default: <name>.<target>.srt)")
    translate_parser.add_argument("--verbose", action="store_true")
    _add_translate_arguments(translate_parser)

    return parser


def _resolve_api_key(args: argparse.Namespace) -> Optional[str]:
    return args.api_key or os.environ.get("TARJAM_API_KEY") or os.environ.get("OPENAI_API_KEY")


def _translation_provider(args: argparse.Namespace):
    glossary = translate.load_glossary(args.glossary)
    return translate.make_provider(
        args.provider,
        source=args.source_lang,
        target=args.target_lang,
        api_key=_resolve_api_key(args),
        base_url=args.base_url,
        model=args.model,
        glossary=glossary,
        verbose=getattr(args, "verbose", False),
    ), glossary


def _report_warnings(warnings: Sequence[str]) -> None:
    for warning in warnings:
        print("  warning: %s" % warning, file=sys.stderr)


def _resolve_bidi(args: argparse.Namespace) -> bool:
    """Decide whether to put mixed lines into visual order before rendering."""
    if args.bidi == "on":
        return True
    if args.bidi == "off":
        return False
    try:
        ffmpeg = render.find_binary("ffmpeg")
        ffprobe = render.find_binary("ffprobe")
    except render.RenderError:
        return False
    verdict = bidi.detect(ffmpeg, ffprobe, render.font_folder())
    if verdict is None:
        print(
            "  note: could not check this ffmpeg for bidi support, lines left as written",
            file=sys.stderr,
        )
        return False
    if not verdict:
        print(
            "  note: this ffmpeg lays mixed Arabic/Latin lines out left to right, so "
            "they are put into visual order first (--bidi off to keep the text as written)",
            file=sys.stderr,
        )
    return not verdict


def cmd_burn(args: argparse.Namespace) -> int:
    video = Path(args.video)
    subs = Path(args.subtitles)
    if not video.exists():
        raise render.RenderError("no such video: %s" % video)
    if not subs.exists():
        raise render.RenderError("no such subtitle file: %s" % subs)

    info = render.probe(video)
    cues = srt.load(subs)
    if not cues:
        raise render.RenderError("no subtitles found in %s" % subs)

    if args.translate:
        provider, glossary = _translation_provider(args)
        print("translating %d cues with %s..." % (len(cues), args.provider))
        cues = translate.translate_cues(cues, provider, glossary)
        if args.save_translation:
            srt.save(args.save_translation, cues)
            print("  saved %s" % args.save_translation)

    laid_out, warnings = layout.reflow(cues, _layout_options(args))
    if not laid_out:
        raise render.RenderError("nothing left to draw after cleaning the subtitles")

    if _resolve_bidi(args):
        laid_out = [
            Cue(cue.index, cue.start, cue.end, [bidi.to_visual(line) for line in cue.lines])
            for cue in laid_out
        ]

    size = args.font_size or render.default_font_size(info)
    style = ass.Style(
        font=args.font,
        size=size,
        color=args.color,
        outline_color=args.outline_color,
        outline=args.outline if args.outline is not None else render.default_outline(size),
        shadow=args.shadow if args.shadow is not None else render.default_shadow(size),
        blur=args.blur,
        margin_v=args.margin_v if args.margin_v is not None else render.default_margin(info),
        margin_h=max(16, int(round(info.width * 0.04))),
        alignment=2 if args.position == "bottom" else 8,
        bold=not args.no_bold,
    )

    output = Path(args.output) if args.output else video.with_name("%s.ar.mp4" % video.stem)

    print("%s  %dx%d  %.1fs  %d cues -> %d captions" % (video.name, info.width, info.height, info.duration, len(cues), len(laid_out)))
    print("font: %s %dpx, outline %.1f, %s" % (style.font, style.size, style.outline, args.position))
    _report_warnings(warnings)

    if args.dry_run:
        if args.keep_ass:
            keep = Path(args.keep_ass)
        else:
            keep = output.with_suffix(".ass")
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text(ass.build(laid_out, info.width, info.height, style), encoding="utf-8")
        print("dry run: wrote %s" % keep)
        return 0

    render.burn(
        video,
        laid_out,
        output,
        style,
        info,
        crf=args.crf,
        preset=args.preset,
        keep_ass=Path(args.keep_ass) if args.keep_ass else None,
        extra_font_dirs=[Path(folder) for folder in args.font_dir],
        verbose=args.verbose,
    )
    written = output.stat().st_size
    readable = "%.1f MB" % (written / (1024 * 1024)) if written >= 1024 * 1024 else "%d KB" % (written / 1024)
    print("wrote %s (%s)" % (output, readable))
    return 0


def cmd_translate(args: argparse.Namespace) -> int:
    subs = Path(args.subtitles)
    if not subs.exists():
        raise render.RenderError("no such subtitle file: %s" % subs)
    cues = srt.load(subs)
    if not cues:
        raise render.RenderError("no subtitles found in %s" % subs)
    provider, glossary = _translation_provider(args)
    print("translating %d cues with %s..." % (len(cues), args.provider))
    translated = translate.translate_cues(cues, provider, glossary)
    output = Path(args.output) if args.output else subs.with_name("%s.%s.srt" % (subs.stem, args.target_lang))
    srt.save(output, translated)
    print("wrote %s" % output)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    subs = Path(args.subtitles)
    if not subs.exists():
        raise render.RenderError("no such subtitle file: %s" % subs)
    options = _layout_options(args)
    cues = srt.load(subs)
    problems: List[str] = []
    for position, cue in enumerate(cues):
        text = layout.clean_text(" ".join(cue.lines))
        if not text:
            problems.append("cue %d: empty" % cue.index)
            continue
        lines = cue.lines
        for number, line in enumerate(lines, 1):
            visible = layout.clean_text(line)
            if len(visible) > options.max_chars:
                problems.append(
                    "cue %d: line %d is %d characters (max %d)"
                    % (cue.index, number, len(visible), options.max_chars)
                )
        if len(lines) > options.max_lines:
            problems.append("cue %d: %d lines (max %d)" % (cue.index, len(lines), options.max_lines))
        duration = cue.duration
        if duration < options.min_duration:
            problems.append("cue %d: %.2fs on screen (min %.1fs)" % (cue.index, duration, options.min_duration))
        if duration > options.max_duration:
            problems.append("cue %d: %.2fs on screen (max %.1fs)" % (cue.index, duration, options.max_duration))
        cps = len(text) / duration if duration > 0 else 999
        if cps > options.max_cps:
            problems.append("cue %d: %.1f characters/second (max %.0f)" % (cue.index, cps, options.max_cps))
        if position + 1 < len(cues) and cues[position + 1].start < cue.end:
            problems.append("cue %d: overlaps the next cue" % cue.index)

    if not args.quiet:
        print("%s: %d cues" % (subs, len(cues)))
        for problem in problems:
            print("  " + problem)
        print("  %d issue%s" % (len(problems), "" if len(problems) == 1 else "s"))
    return 1 if problems else 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    handlers = {"burn": cmd_burn, "translate": cmd_translate, "check": cmd_check}
    try:
        return handlers[args.command](args)
    except (render.RenderError, translate.TranslationError, FontError, ValueError) as error:
        print("tarjam: error: %s" % error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:  # pragma: no cover
        print("tarjam: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
