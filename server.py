#!/usr/bin/env python3
"""pidgin-llm-tools — translation, phrasebook and text-to-speech helpers for
Nigerian Pidgin, Hausa, Yoruba and Igbo.

Python standard library only (no pip dependencies), so it runs anywhere
Python 3 runs — including Termux.

API:
  GET  /healthz                       service status (never exposes keys)
  GET  /phrasebook?lang=pidgin        offline phrases for one language
                                      (no lang = all languages)
  POST /translate {source, target, text}
                                      AI translation when OPENAI_API_KEY is
                                      set (any OpenAI-compatible provider),
                                      otherwise the offline phrasebook,
                                      clearly labelled "phrasebook (offline)"
  POST /tts {lang, text}              audio when a provider key is set,
                                      honest 501 when not
  GET  /                              single-page web UI

Keys come only from the environment / .env file. They are never committed,
never printed, and are redacted from every log line and error message.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
PHRASEBOOK_DIR = BASE_DIR / "phrasebook"
WEB_DIR = BASE_DIR / "web"

LANGUAGES = {
    "english": "English",
    "pidgin": "Nigerian Pidgin",
    "hausa": "Hausa",
    "yoruba": "Yoruba",
    "igbo": "Igbo",
}
PHRASEBOOK_LANGS = ["pidgin", "hausa", "yoruba", "igbo"]
CATEGORIES = ["greetings", "market", "transport", "emergencies", "numbers"]

MAX_TEXT_LEN = 2000
MAX_BODY_BYTES = 64 * 1024
PROVIDER_TIMEOUT = 30


# --------------------------------------------------------------------------
# Secret handling: keys are never printed and always redacted.
# --------------------------------------------------------------------------

def redact(text):
    """Strip anything that looks like an API key or bearer token."""
    if not isinstance(text, str):
        text = str(text)
    text = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "[redacted]", text)
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9_\-\.]{8,}", r"\1[redacted]", text)
    text = re.sub(
        r"(?i)((?:api[_-]?key|authorization)\s*[:=]\s*)\S+", r"\1[redacted]", text
    )
    return text


def load_dotenv(path=None):
    """Load KEY=VALUE lines from .env into os.environ (never overrides a
    variable that is already set, never prints values)."""
    path = Path(path) if path else BASE_DIR / ".env"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            os.environ.setdefault(key, value)


class Config:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.api_key = (env.get("OPENAI_API_KEY") or "").strip()
        self.base_url = (
            env.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")
        self.model = (env.get("OPENAI_MODEL") or "gpt-4o-mini").strip()
        self.tts_model = (env.get("OPENAI_TTS_MODEL") or "tts-1").strip()
        self.tts_voice = (env.get("OPENAI_TTS_VOICE") or "alloy").strip()
        self.host = (env.get("HOST") or "127.0.0.1").strip()
        try:
            self.port = int(env.get("PORT") or "8000")
        except ValueError:
            self.port = 8000

    @property
    def ai_configured(self):
        return bool(self.api_key)


# --------------------------------------------------------------------------
# Phrasebook (offline, zero keys)
# --------------------------------------------------------------------------

def load_phrasebook():
    books = {}
    for lang in PHRASEBOOK_LANGS:
        path = PHRASEBOOK_DIR / f"{lang}.json"
        with open(path, encoding="utf-8") as f:
            books[lang] = json.load(f)
    return books


def _norm(text):
    text = text.strip().lower()
    text = re.sub(r"[^\w\s']", "", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text)
    return text


def _flat_entries(book):
    for category, entries in book.get("categories", {}).items():
        for entry in entries:
            yield category, entry


def phrasebook_lookup(books, source, target, text):
    """Offline lookup. Returns (translation_or_None, matched, note).

    English -> Nigerian language: match the English side of the target book.
    Nigerian language -> English: match the translation side of the source
    book. Nigerian -> Nigerian: pivot through English.
    """
    needle = _norm(text)
    if source == "english":
        for category, entry in _flat_entries(books[target]):
            if _norm(entry["english"]) == needle:
                return entry["translation"], True, f"Matched phrasebook entry ({category})."
        return None, False, (
            "No offline phrasebook match for this text. "
            "Add an API key in .env for AI translation."
        )
    if target == "english":
        for category, entry in _flat_entries(books[source]):
            if _norm(entry["translation"]) == needle:
                return entry["english"], True, f"Matched phrasebook entry ({category})."
        return None, False, (
            "No offline phrasebook match for this text. "
            "Add an API key in .env for AI translation."
        )
    english_text, matched, _ = phrasebook_lookup(books, source, "english", text)
    if not matched:
        return None, False, (
            "No offline phrasebook match for this text. "
            "Add an API key in .env for AI translation."
        )
    out, matched2, _ = phrasebook_lookup(books, "english", target, english_text)
    if matched2:
        return out, True, "Matched phrasebook entry (via English)."
    return None, False, (
        "No offline phrasebook match for this text. "
        "Add an API key in .env for AI translation."
    )


# --------------------------------------------------------------------------
# AI provider calls (any OpenAI-compatible endpoint)
# --------------------------------------------------------------------------

def _provider_request(config, path, payload):
    url = config.base_url + path
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST"
    )
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {config.api_key}")
    return urllib.request.urlopen(req, timeout=PROVIDER_TIMEOUT)


def ai_translate(config, source, target, text):
    payload = {
        "model": config.model,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"You are a translator. Translate the user's text from "
                    f"{LANGUAGES[source]} to {LANGUAGES[target]}. "
                    f"Output only the translation, with no explanation."
                ),
            },
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
    }
    with _provider_request(config, "/chat/completions", payload) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def ai_tts(config, text):
    payload = {"model": config.tts_model, "voice": config.tts_voice, "input": text}
    with _provider_request(config, "/audio/speech", payload) as resp:
        return resp.read(), resp.headers.get_content_type() or "audio/mpeg"


# --------------------------------------------------------------------------
# HTTP handler
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    config = None  # set by make_server
    books = None   # set by make_server
    server_version = "pidgin-llm-tools/1.0"

    # -- helpers ----------------------------------------------------------

    def log_message(self, fmt, *args):
        # Never log headers or bodies; redact anything key-like just in case.
        sys.stderr.write(
            "%s - %s\n" % (self.address_string(), redact(fmt % args))
        )

    def _json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status, message):
        self._json(status, {"error": redact(message)})

    def _read_json_body(self):
        length = self.headers.get("Content-Length")
        if length is None:
            raise ValueError("missing Content-Length")
        try:
            n = int(length)
        except ValueError:
            raise ValueError("invalid Content-Length")
        if n < 0 or n > MAX_BODY_BYTES:
            raise ValueError("request body too large")
        raw = self.rfile.read(n)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("request body must be valid JSON")
        if not isinstance(data, dict):
            raise ValueError("request body must be a JSON object")
        return data

    @staticmethod
    def _valid_lang(value):
        return isinstance(value, str) and value.strip().lower() in LANGUAGES

    @staticmethod
    def _valid_text(value):
        return (
            isinstance(value, str)
            and bool(value.strip())
            and len(value) <= MAX_TEXT_LEN
        )

    # -- routes -----------------------------------------------------------

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/healthz":
            counts = {
                lang: sum(
                    len(entries)
                    for entries in self.books[lang].get("categories", {}).values()
                )
                for lang in PHRASEBOOK_LANGS
            }
            self._json(200, {
                "status": "ok",
                "ai_configured": self.config.ai_configured,
                "languages": list(LANGUAGES.keys()),
                "phrasebook_phrases": counts,
            })
        elif path == "/phrasebook":
            params = parse_qs(parsed.query)
            lang_values = params.get("lang", [])
            if not lang_values:
                self._json(200, {"phrasebooks": self.books})
                return
            lang = lang_values[0].strip().lower()
            if lang not in PHRASEBOOK_LANGS:
                self._error(
                    400,
                    "lang must be one of: " + ", ".join(PHRASEBOOK_LANGS)
                    + " (omit lang for all phrasebooks)",
                )
                return
            self._json(200, self.books[lang])
        elif path in ("/", "/index.html"):
            index = WEB_DIR / "index.html"
            try:
                body = index.read_bytes()
            except OSError:
                self._error(500, "web UI file missing")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._error(404, "not found")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/translate":
            self._handle_translate()
        elif path == "/tts":
            self._handle_tts()
        else:
            self._error(404, "not found")

    # -- endpoint logic ----------------------------------------------------

    def _handle_translate(self):
        try:
            data = self._read_json_body()
        except ValueError as e:
            self._error(400, str(e))
            return
        source = data.get("source")
        target = data.get("target")
        text = data.get("text")
        if not self._valid_lang(source):
            self._error(400, "source must be one of: " + ", ".join(LANGUAGES))
            return
        if not self._valid_lang(target):
            self._error(400, "target must be one of: " + ", ".join(LANGUAGES))
            return
        source = source.strip().lower()
        target = target.strip().lower()
        if source == target:
            self._error(400, "source and target must be different languages")
            return
        if not self._valid_text(text):
            self._error(
                400,
                f"text must be a non-empty string of at most {MAX_TEXT_LEN} characters",
            )
            return
        text = text.strip()

        if self.config.ai_configured:
            try:
                translation = ai_translate(self.config, source, target, text)
                self._json(200, {
                    "translation": translation,
                    "source_engine": "ai",
                    "matched": True,
                    "note": "Translated by the configured AI provider.",
                })
                return
            except Exception as e:  # provider down, bad key, timeout, ...
                # Honest fallback: phrasebook, clearly labelled, reason given
                # with any key material redacted.
                translation, matched, note = phrasebook_lookup(
                    self.books, source, target, text
                )
                self._json(200, {
                    "translation": translation,
                    "source_engine": "phrasebook (offline)",
                    "matched": matched,
                    "note": (
                        "AI provider error (" + redact(str(e))[:200]
                        + ") — fell back to the offline phrasebook. " + note
                    ),
                })
                return

        translation, matched, note = phrasebook_lookup(
            self.books, source, target, text
        )
        self._json(200, {
            "translation": translation,
            "source_engine": "phrasebook (offline)",
            "matched": matched,
            "note": note,
        })

    def _handle_tts(self):
        try:
            data = self._read_json_body()
        except ValueError as e:
            self._error(400, str(e))
            return
        lang = data.get("lang")
        text = data.get("text")
        if not self._valid_lang(lang):
            self._error(400, "lang must be one of: " + ", ".join(LANGUAGES))
            return
        if not self._valid_text(text):
            self._error(
                400,
                f"text must be a non-empty string of at most {MAX_TEXT_LEN} characters",
            )
            return
        if not self.config.ai_configured:
            self._json(501, {
                "error": (
                    "Text-to-speech needs an AI provider key. Set "
                    "OPENAI_API_KEY in .env (any OpenAI-compatible provider) "
                    "and restart. The phrasebook and offline translation "
                    "work without a key."
                )
            })
            return
        try:
            audio, content_type = ai_tts(self.config, text.strip())
        except Exception as e:
            self._error(502, "TTS provider error: " + redact(str(e))[:200])
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        self.wfile.write(audio)


def make_server(config=None, books=None):
    config = config if config is not None else Config()
    books = books if books is not None else load_phrasebook()
    handler = type("BoundHandler", (Handler,), {"config": config, "books": books})
    return ThreadingHTTPServer((config.host, config.port), handler)


def main():
    load_dotenv()
    config = Config()
    server = make_server(config)
    host, port = server.server_address[:2]
    mode = "AI provider configured" if config.ai_configured else (
        "offline phrasebook mode (no API key set)"
    )
    print(f"pidgin-llm-tools listening on http://{host}:{port} — {mode}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)


if __name__ == "__main__":
    main()
