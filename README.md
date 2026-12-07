# tarjam · ترجم

Burn Arabic subtitles into a video, correctly.

`tarjam` takes a video and an `.srt` file and writes a new video with the
Arabic burned in: letters joined properly, lines reading right to left,
punctuation on the correct side, a bundled open licensed Arabic font, and
caption rules that fit a phone screen. It can also translate an English `.srt`
to Arabic first, so an English video with Arabic captions is one command.

Everything runs locally. No account, no upload, no service.

## Why this exists

Arabic subtitles usually break in one of four ways:

- The letters come out disconnected (`م ش ك ل ة` instead of `مشكلة`) because the
  tool has no Arabic shaping.
- The line reads backwards, or a question mark lands at the wrong end.
- The font is a calligraphic face that looks beautiful in a title and is slow
  to read at caption size on a phone.
- The caption is three lines of 60 characters, so it cannot be read before it
  disappears.

`tarjam` fixes all four in one step, and refuses to guess: every rule it applies
is printed, and `tarjam check` tells you what is wrong with a subtitle file
before you spend time rendering it.

## Before and after

Same frame, before and after `tarjam burn`:

![before](examples/before.jpg)
![after](examples/after.jpg)

The clip is the ten second Big Buck Bunny sample (CC-BY, Blender Foundation);
the Arabic lines in `examples/demo.ar.srt` were written for it. The rendered
file is `examples/demo-after.mp4`.

## Install

You need Python 3.9 or newer and an `ffmpeg` build with libass. Most package
manager builds have it.

```bash
# macOS
brew install ffmpeg

# Debian / Ubuntu
sudo apt install ffmpeg

# Fedora
sudo dnf install ffmpeg
```

Then:

```bash
git clone https://github.com/kiroalex2/tarjam.git
cd tarjam
pip install .
```

Check the install:

```bash
tarjam --version
```

## Quick start

Burn an Arabic subtitle file into a video:

```bash
tarjam burn video.mp4 arabic.srt -o video-ar.mp4
```

English video, Arabic captions, one command:

```bash
tarjam burn video.mp4 english.srt -o video-ar.mp4 --translate
```

That translates with the free keyless backend. For better wording, point it at
any OpenAI compatible model (OpenAI, OpenRouter, Groq, a local Ollama):

```bash
export TARJAM_API_KEY=sk-...
tarjam burn video.mp4 english.srt -o video-ar.mp4 --translate \
    --provider openai --model gpt-4o-mini

# or fully offline, with Ollama running locally
tarjam burn video.mp4 english.srt -o video-ar.mp4 --translate \
    --provider ollama --model qwen2.5:7b
```

Translate without rendering:

```bash
tarjam translate english.srt -o arabic.srt --provider mymemory
```

Check a subtitle file before rendering:

```bash
tarjam check arabic.srt
```

```
arabic.srt: 4 cues
  cue 1: line 1 is 58 characters (max 42)
  cue 1: 22.3 characters/second (max 17)
  cue 2: line 1 is 49 characters (max 42)
  3 issues
```

## What it applies

| Rule | Default | Flag |
| --- | --- | --- |
| Lines per caption | 2 | `--max-lines` |
| Characters per line | 42 | `--max-chars` |
| Reading speed | 17 characters/second | `--max-cps` |
| Font | Almarai Bold (OFL, bundled) | `--font`, `--no-bold` |
| Size | 6.4% of the frame's short side (46 px on a 720 px frame) | `--font-size` |
| Outline | 8.3% of the font size, black (3.8 px at 46 px) | `--outline`, `--outline-color` |
| Shadow | 4.3% of the font size | `--shadow` |
| Position | bottom centre, 5% from the edge | `--position`, `--margin-v` |
| Punctuation | Arabic `، ؛ ؟` instead of `, ; ?` | `--no-arabic-punctuation` |
| Digits | left as written | `--digits arabic` / `western` |

Long cues are split at sentence and clause boundaries and the time is shared out
by character count, so nothing is dropped and nothing overlaps the next caption.
`--keep-ass out.ass` writes the generated ASS script so you can inspect or hand
edit it.

The rules come from two Arabic subtitling guides that agree with each other:
[arabicfont.net](https://arabicfont.net/use/video/) on what on screen Arabic
needs (an open, low contrast sans, medium to bold, extra room for marks and
descenders, no calligraphic faces) and
[thebes.international](https://thebes.international/en/guide/video-subtitles.html)
on the RTL pitfalls (shaping, punctuation landing at the wrong end, digit
conventions).

## Mixed Arabic and Latin lines

A line like `التطبيق موجود على App Store` contains two runs, one Arabic and one
Latin, and the Unicode bidi algorithm decides which one sits where. `tarjam`
checks what the local renderer does with such a line, by rendering a two word
probe once per run, and if the renderer lays the runs out in logical order
instead of right to left it puts them into visual order before rendering. You
will see one line of output when that happens. `--bidi on` forces it, `--bidi
off` leaves the text exactly as written.

`examples/stress.ar.srt` is the awkward set used to check this: a brand name
first, a year first, guillemets, and a Latin pair that must not be split across
two lines.

## Translation notes

`--provider mymemory` uses the public MyMemory API: no account, no key, a daily
character quota, and plain machine translation quality. It is fine for a first
pass and for short clips. It is not a substitute for a translator.

`--provider openai` and `--provider ollama` send the whole file in batches with
instructions (keep one item per cue, keep names and numbers, keep it short) and
return a JSON array, so the wording is coherent across the file.

`--glossary terms.txt` keeps your wording consistent. One `term = translation`
per line:

```
Big Buck Bunny = Big Buck Bunny
grace = النعمة
```

Timings never change: only the text of each cue is replaced. With `mymemory`
the terms are swapped for tokens before the request and put back afterwards, so
a name stays exactly as you wrote it; with a model the glossary goes into the
prompt.

## Requirements and limits

- Output is H.264 + AAC in MP4, 8-bit 4:2:0, faststart. Audio is copied when the
  container allows it, re-encoded otherwise.
- The generated ASS is written for libass (which is what ffmpeg uses). It is not
  meant to be opened in other players.
- `--translate` needs network access for MyMemory, or a reachable model endpoint.
- Right-to-left text depends on the renderer; run `tarjam burn --dry-run
  --keep-ass out.ass` to look at what will be drawn.

## Development

```bash
python -m unittest discover -s tests -v
```

No third party Python packages, before or after install. The only requirement is
ffmpeg with libass.

## License

MIT, see [LICENSE](LICENSE).

The bundled font is Almarai, licensed under the SIL Open Font License 1.1, see
[tarjam/fonts/OFL.txt](tarjam/fonts/OFL.txt).
