# pidgin-llm-tools

Translation, phrasebook and text-to-speech helpers for **Nigerian Pidgin,
Hausa, Yoruba and Igbo** — languages mainstream AI tools underserve.

It runs on your own machine (localhost), needs **no account and no API key**
to be useful, and is written in pure Python standard library — nothing to
`pip install`.

**Live service:** <https://pidgin-llm-tools.100kelick.workers.dev> — use it in
your browser, no install needed (phrasebook first, AI for the rest; see
"Live service" below).

- **Offline phrasebook** — 46 everyday phrases per language (greetings,
  market, transport, emergencies, numbers), stored as simple JSON files you
  can edit and contribute to.
- **AI translation (optional)** — bring your own key for *any*
  OpenAI-compatible provider (OpenAI, Groq, OpenRouter, DeepSeek, a local
  Ollama server, …). Without a key, translation falls back to the
  phrasebook and says so.
- **Text-to-speech (optional)** — works when a provider key is configured;
  returns an honest `501` with an explanation when not.
- **Single-page web UI** — translator with language pickers, a clear badge
  showing whether an answer came from **AI** or the **offline phrasebook**,
  and a phrasebook browser.

## Live service

The live service runs at <https://pidgin-llm-tools.100kelick.workers.dev>
(Cloudflare Workers). It serves the same web UI and phrasebook data as this
repo, plus real AI translation via **Cloudflare Workers AI**
(`@cf/meta/llama-3.3-70b-instruct-fp8-fast`): phrasebook exact matches
answer first (labelled `phrasebook (offline)`), everything else is
translated by the AI (labelled `ai (Workers AI)`). Text-to-speech works
for English (`@cf/deepgram/aura-2-en`); other languages return an honest
`501`. AI quality varies by language — verify important translations with
a native speaker. The service runs on Cloudflare's free tier, so heavy use
may rate-limit. Self-hosting (below) lets you bring your own provider key
instead.

## Quick start

### Linux (bash)

```bash
git clone https://github.com/k3lick/pidgin-llm-tools.git
cd pidgin-llm-tools
bash install.sh
```

Then open <http://127.0.0.1:8000>. Stop it with `bash stop.sh`.

### macOS

```bash
git clone https://github.com/k3lick/pidgin-llm-tools.git
cd pidgin-llm-tools
bash install.sh
```

Then open <http://127.0.0.1:8000>. Stop it with `bash stop.sh`.
Needs `python3` (if missing: `xcode-select --install` or `brew install python`).

### Termux (Android)

```bash
pkg install python git
git clone https://github.com/k3lick/pidgin-llm-tools.git
cd pidgin-llm-tools
bash install.sh
```

Then open <http://127.0.0.1:8000> in your phone browser. Keep Termux awake
(wake-lock) while you use it.

### PowerShell (Windows)

```powershell
git clone https://github.com/k3lick/pidgin-llm-tools.git
cd pidgin-llm-tools
.\install.ps1
```

Then open <http://127.0.0.1:8000>. Stop it with `.\stop.ps1`.
(Python 3 must be on your PATH. The PowerShell scripts were syntax-reviewed
but not executed on the build machine, which has no PowerShell.)

You can also run the server directly: `python3 server.py`.

## Adding an API key (optional)

Everything works without a key. To enable AI translation and TTS, copy
`.env.example` to `.env` (the installers do this for you) and set:

```ini
OPENAI_API_KEY=your-key-here
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

- `OPENAI_BASE_URL` can point at any OpenAI-compatible endpoint, e.g.
  `https://api.groq.com/openai/v1`, `https://openrouter.ai/api/v1`, or a
  local Ollama server at `http://127.0.0.1:11434/v1`.
- `OPENAI_TTS_MODEL` / `OPENAI_TTS_VOICE` control text-to-speech.
- `HOST` / `PORT` control where the server listens (default
  `127.0.0.1:8000`).

Your key lives **only** in `.env` on your machine. It is never committed
(`.env` is git-ignored), never printed, and is redacted from every log line
and error message. If the AI provider is unreachable, translation falls
back to the offline phrasebook and the response says so.

## API

| Endpoint | Description |
|---|---|
| `GET /healthz` | Status, whether AI is configured, phrase counts. Never exposes keys. |
| `GET /phrasebook?lang=pidgin` | Offline phrases for one language (`pidgin`, `hausa`, `yoruba`, `igbo`). Omit `lang` for all. |
| `POST /translate` | `{source, target, text}` → `{translation, source_engine, matched, note}`. `source_engine` is `"ai"` or `"phrasebook (offline)"`. |
| `POST /tts` | `{lang, text}` → audio when a key is configured; honest `501` when not. |
| `GET /` | The web UI. |

Languages: `english`, `pidgin`, `hausa`, `yoruba`, `igbo`. Text is capped
at 2,000 characters per request.

```bash
curl -s -X POST http://127.0.0.1:8000/translate \
  -H 'Content-Type: application/json' \
  -d '{"source":"english","target":"pidgin","text":"Thank you"}'
# {"translation": "Tank you well-well", "source_engine": "phrasebook (offline)", ...}
```

Offline matching is exact (after normalising case and punctuation) against
the bundled phrases, and Nigerian-language → Nigerian-language requests
pivot through English.

## Contributing phrases

Each language has one JSON file in `phrasebook/` (`pidgin.json`,
`hausa.json`, `yoruba.json`, `igbo.json`). They are marked
community-editable. To add or fix a phrase, edit the right file and keep
the same shape:

```json
{
  "categories": {
    "greetings": [
      {"english": "Good evening", "translation": "..."}
    ]
  }
}
```

Categories are `greetings`, `market`, `transport`, `emergencies` and
`numbers`. Use standard orthography where one exists (Yoruba tone marks,
Igbo dotted vowels ị ọ ụ, Hausa hooked letters ɓ ɗ). Real, everyday
phrases only — corrections from native speakers are especially welcome.

## Honest quality notes

- **Phrasebook:** a small, fixed seed set (46 phrases per language). It is
  accurate for those phrases but cannot translate anything outside them,
  and spoken forms vary by region and dialect.
- **AI translation:** quality **varies a lot** by provider, model and
  language. Hausa, Yoruba, Igbo and Nigerian Pidgin support is uneven
  across models — some handle Hausa well and Pidgin poorly, or produce
  overly formal Yoruba. Treat AI output as a draft and verify anything
  important with a native speaker.
- **Text-to-speech:** provider voices are general-purpose voices, not
  native speakers of these languages. Pronunciation of Pidgin, Hausa,
  Yoruba and Igbo will be approximate, and tone (which changes meaning in
  Yoruba and Igbo) may be wrong.

## Honest limits

- Offline mode only matches bundled phrases — it is a phrasebook, not a
  translator.
- No speech-to-text; TTS only, and only with a provider key.
- The server has **no login of its own**. It binds to `127.0.0.1` by
  default — keep it that way, or put it behind your own authenticated
  reverse proxy before exposing it anywhere.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The suite covers offline phrasebook lookup, fallback labelling, input
validation, key redaction, the honest TTS `501`, and the AI path against a
local stub provider (no real key needed).

## Files

| File | Purpose |
|---|---|
| `server.py` | The whole backend (Python standard library only). |
| `web/index.html` | Single-page UI (no external assets). |
| `phrasebook/*.json` | Community-editable phrase data. |
| `tests/test_api.py` | Test suite. |
| `install.sh` / `stop.sh` | Bash + Termux install/start/stop. |
| `install.ps1` / `stop.ps1` | PowerShell install/start/stop. |
| `.env.example` | Configuration template (copy to `.env`). |

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Kelick (Obi Emeka).
