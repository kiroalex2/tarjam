# Changelog

## 0.1.0 - 2026-12-07

First release.

- `tarjam burn`: burns an Arabic `.srt` into a video with ffmpeg and libass.
- Bundled Almarai Bold (SIL Open Font License 1.1), loaded from the package, so
  no system font install is needed.
- Arabic caption rules: two lines, 42 characters a line, 17 characters a second,
  outline and shadow for moving footage, Arabic punctuation, optional Arabic
  digits.
- Long cues are split at sentence boundaries with the time shared by character
  count, and captions never overlap the next one.
- `tarjam translate`: English to Arabic with the free MyMemory backend, any
  OpenAI compatible endpoint, or a local Ollama model. Timings are preserved and
  a glossary file keeps wording consistent.
- `tarjam burn --translate`: the whole chain in one command.
- `tarjam check`: reports line length, reading speed, line count, duration and
  overlap problems before rendering.
- Mixed Arabic/Latin lines: probes the local renderer once and puts the runs into
  visual order when the renderer would otherwise lay them out left to right.
- No third party Python dependencies.
