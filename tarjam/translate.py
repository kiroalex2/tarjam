"""English to Arabic subtitle translation.

Two kinds of provider:

* ``mymemory`` - free, no account, no key. Fine for a first pass and for short
  clips; it is plain machine translation, so it reads like machine translation.
* ``openai`` - any OpenAI compatible chat completions endpoint: OpenAI,
  OpenRouter, Groq, or a local Ollama / LM Studio server. Better wording,
  because the whole subtitle file goes in one prompt with instructions.

The timings never change: only the text of each cue is replaced.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .srt import Cue


class TranslationError(RuntimeError):
    pass


LANGUAGE_NAMES = {
    "en": "English",
    "ar": "Arabic",
    "fr": "French",
    "es": "Spanish",
    "de": "German",
    "tr": "Turkish",
}

SYSTEM_PROMPT = (
    "You translate subtitles from {source} to {target}.\n"
    "Rules:\n"
    "- Translate every item, keep the same order and the same number of items.\n"
    "- One item is one subtitle line: never merge items and never split one.\n"
    "- Keep it short enough to read on screen. Prefer plain, spoken wording.\n"
    "- Keep names, numbers and brands as they are.\n"
    "- Do not add notes, transliteration or quotation marks around the answer.\n"
    "{glossary}"
    "Reply with a JSON array of strings only."
)


def _post_json(url: str, payload: dict, headers: Dict[str, str], timeout: int = 90) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:600]
        raise TranslationError("HTTP %s from %s: %s" % (error.code, url, detail)) from error
    except urllib.error.URLError as error:
        raise TranslationError("could not reach %s: %s" % (url, error.reason)) from error


class MyMemoryProvider:
    """Free public API. No key. Rate limited, so we pace the requests."""

    name = "mymemory"
    endpoint = "https://api.mymemory.translated.net/get"
    # No prompt to explain a glossary to, so terms are swapped for tokens
    # before the request and put back afterwards.
    protect_glossary = True

    def __init__(self, source: str = "en", target: str = "ar", delay: float = 0.4, verbose: bool = False):
        self.source = source
        self.target = target
        self.delay = delay
        self.verbose = verbose

    def _translate_one(self, text: str) -> str:
        query = urllib.parse.urlencode(
            {"q": text[:480], "langpair": "%s|%s" % (self.source, self.target)}
        )
        url = "%s?%s" % (self.endpoint, query)
        try:
            with urllib.request.urlopen(url, timeout=45) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as error:
            raise TranslationError("MyMemory returned HTTP %s" % error.code) from error
        except urllib.error.URLError as error:
            raise TranslationError("could not reach MyMemory: %s" % error.reason) from error
        if data.get("quotaFinished"):
            raise TranslationError(
                "the free MyMemory quota is used up for today; use --provider openai "
                "with your own key or a local model"
            )
        status = str(data.get("responseStatus", "200"))
        translated = (data.get("responseData") or {}).get("translatedText") or ""
        if status not in ("200", "403") and not translated:
            raise TranslationError("MyMemory error %s: %s" % (status, data.get("responseDetails")))
        translated = re.sub(r"<[^>]+>", "", translated).strip()
        if not translated:
            raise TranslationError("MyMemory returned an empty translation")
        return translated

    def translate(self, texts: Sequence[str]) -> List[str]:
        output: List[str] = []
        for position, text in enumerate(texts):
            if position and self.delay:
                time.sleep(self.delay)
            output.append(self._translate_one(text))
        return output


class OpenAIProvider:
    """Any OpenAI compatible /chat/completions endpoint."""

    name = "openai"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        source: str = "en",
        target: str = "ar",
        glossary: Optional[Dict[str, str]] = None,
        batch_chars: int = 2000,
        batch_items: int = 20,
        verbose: bool = False,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.source = LANGUAGE_NAMES.get(source, source)
        self.target = LANGUAGE_NAMES.get(target, target)
        self.glossary = glossary or {}
        self.batch_chars = batch_chars
        self.batch_items = batch_items
        self.verbose = verbose

    def _system_prompt(self) -> str:
        glossary = ""
        if self.glossary:
            lines = "; ".join("%s = %s" % (key, value) for key, value in self.glossary.items())
            glossary = "- Use this wording for these terms: %s\n" % lines
        return SYSTEM_PROMPT.format(
            source=self.source, target=self.target, glossary=glossary
        )

    def _batches(self, texts: Sequence[str]) -> List[List[int]]:
        batches: List[List[int]] = []
        current: List[int] = []
        size = 0
        for index, text in enumerate(texts):
            if current and (size + len(text) > self.batch_chars or len(current) >= self.batch_items):
                batches.append(current)
                current = []
                size = 0
            current.append(index)
            size += len(text)
        if current:
            batches.append(current)
        return batches

    def _parse(self, content: str, expected: int) -> List[str]:
        cleaned = content.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            start = cleaned.find("[")
            end = cleaned.rfind("]")
            if start == -1 or end == -1:
                raise TranslationError("model did not return a JSON array: %r" % content[:300])
            data = json.loads(cleaned[start : end + 1])
        if not isinstance(data, list) or len(data) != expected:
            raise TranslationError(
                "model returned %s items, expected %d" % (len(data) if isinstance(data, list) else "no", expected)
            )
        return [str(item).strip() for item in data]

    def _call(self, texts: List[str]) -> List[str]:
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": self._system_prompt()},
                {"role": "user", "content": json.dumps(texts, ensure_ascii=False)},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer %s" % self.api_key
        url = "%s/chat/completions" % self.base_url
        last_error: Optional[Exception] = None
        for attempt in range(3):
            try:
                data = _post_json(url, payload, headers)
                content = data["choices"][0]["message"]["content"]
                return self._parse(content, len(texts))
            except (KeyError, IndexError, TypeError) as error:
                raise TranslationError("unexpected response from %s: %s" % (url, str(data)[:300])) from error
            except TranslationError as error:
                last_error = error
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        raise last_error or TranslationError("translation failed")

    def translate(self, texts: Sequence[str]) -> List[str]:
        output = [""] * len(texts)
        for batch in self._batches(texts):
            translated = self._call([texts[index] for index in batch])
            for index, value in zip(batch, translated):
                output[index] = value
        return output


def load_glossary(path: Optional[str]) -> Dict[str, str]:
    """Read ``term = translation`` lines."""
    if not path:
        return {}
    glossary: Dict[str, str] = {}
    with open(path, "r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, value = line.partition("=")
            elif "\t" in line:
                key, _, value = line.partition("\t")
            else:
                continue
            key = key.strip()
            value = value.strip()
            if key and value:
                glossary[key] = value
    return glossary


def make_provider(
    provider: str,
    source: str = "en",
    target: str = "ar",
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    glossary: Optional[Dict[str, str]] = None,
    verbose: bool = False,
):
    if provider == "mymemory":
        return MyMemoryProvider(source=source, target=target, verbose=verbose)
    if provider in ("openai", "ollama", "local"):
        if provider == "ollama":
            base_url = base_url or "http://127.0.0.1:11434/v1"
            model = model or "qwen2.5:7b"
            api_key = api_key or "ollama"
        else:
            model = model or "gpt-4o-mini"
        if not api_key:
            raise TranslationError(
                "no API key. Set TARJAM_API_KEY or OPENAI_API_KEY, or pass --api-key. "
                "Use --provider mymemory for a free keyless pass."
            )
        return OpenAIProvider(
            api_key=api_key,
            base_url=base_url or "https://api.openai.com/v1",
            model=model,
            source=source,
            target=target,
            glossary=glossary,
            verbose=verbose,
        )
    raise TranslationError("unknown provider: %s" % provider)


def apply_glossary(text: str, glossary: Dict[str, str]) -> str:
    for source_term, target_term in glossary.items():
        if source_term in text:
            text = text.replace(source_term, target_term)
    return text


def translate_cues(
    cues: Sequence[Cue], provider, glossary: Optional[Dict[str, str]] = None
) -> List[Cue]:
    """Translate cue text, keeping every timing exactly as it was."""
    glossary = glossary or {}
    texts = [" ".join(cue.lines).strip() for cue in cues]
    protect = bool(glossary) and getattr(provider, "protect_glossary", False)
    tokens: Dict[str, str] = {}
    if protect:
        for number, source_term in enumerate(glossary):
            token = "QZX%dQZX" % number
            tokens[token] = glossary[source_term]
            texts = [text.replace(source_term, token) for text in texts]
    translated = provider.translate(texts)
    output: List[Cue] = []
    for cue, text in zip(cues, translated):
        text = text.strip()
        for token, target_term in tokens.items():
            text = text.replace(token, target_term)
        text = apply_glossary(text, glossary)
        output.append(Cue(cue.index, cue.start, cue.end, [text]))
    return output
