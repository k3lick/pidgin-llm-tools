"""Tests for pidgin-llm-tools (stdlib unittest only).

Run:  python3 -m unittest discover -s tests -v

Covers: phrasebook lookup offline, translate fallback labelling, input
validation, key redaction, honest TTS error without a key, and the AI path
against a local stub provider (no real key needed).
"""

import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server as app  # noqa: E402

FAKE_KEY = "sk-test-FAKEKEY-do-not-leak-1234567890"


def start_server(config):
    srv = app.make_server(config)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, srv.server_address[1]


def http(method, port, path, body=None, raw=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = raw
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def http_json(method, port, path, body=None, raw=None):
    status, payload, _ = http(method, port, path, body=body, raw=raw)
    return status, json.loads(payload.decode("utf-8"))


class StubProviderHandler(BaseHTTPRequestHandler):
    """A fake OpenAI-compatible provider for testing the AI path."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        if self.path.endswith("/chat/completions"):
            payload = json.dumps({
                "choices": [{"message": {"content": "Stub translation"}}]
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif self.path.endswith("/audio/speech"):
            payload = b"FAKE-AUDIO-BYTES"
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self.send_response(404)
            self.end_headers()


class OfflineServerTests(unittest.TestCase):
    """Server with NO API key: phrasebook fallback must work and be labelled."""

    @classmethod
    def setUpClass(cls):
        cls.server, cls.port = start_server(
            app.Config(env={"HOST": "127.0.0.1", "PORT": "0"})
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_healthz_ok_and_no_key_material(self):
        status, data = http_json("GET", self.port, "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertFalse(data["ai_configured"])
        self.assertNotIn("sk-", json.dumps(data))

    def test_phrasebook_lookup_offline_each_language(self):
        for lang in ("pidgin", "hausa", "yoruba", "igbo"):
            status, data = http_json("GET", self.port, f"/phrasebook?lang={lang}")
            self.assertEqual(status, 200, lang)
            self.assertEqual(data["language"], lang)
            self.assertTrue(data["community_editable"])
            total = sum(len(v) for v in data["categories"].values())
            self.assertGreaterEqual(total, 40, f"{lang} has only {total} phrases")
            for cat in ("greetings", "market", "transport", "emergencies", "numbers"):
                self.assertIn(cat, data["categories"], f"{lang} missing {cat}")

    def test_phrasebook_all_languages_without_param(self):
        status, data = http_json("GET", self.port, "/phrasebook")
        self.assertEqual(status, 200)
        self.assertEqual(
            sorted(data["phrasebooks"].keys()), ["hausa", "igbo", "pidgin", "yoruba"]
        )

    def test_phrasebook_invalid_lang_rejected(self):
        status, data = http_json("GET", self.port, "/phrasebook?lang=klingon")
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_translate_fallback_labelled(self):
        status, data = http_json("POST", self.port, "/translate", {
            "source": "english", "target": "pidgin", "text": "Thank you",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["source_engine"], "phrasebook (offline)")
        self.assertTrue(data["matched"])
        self.assertEqual(data["translation"], "Tank you well-well")

    def test_translate_reverse_lookup(self):
        status, data = http_json("POST", self.port, "/translate", {
            "source": "hausa", "target": "english", "text": "Na gode",
        })
        self.assertEqual(status, 200)
        self.assertTrue(data["matched"])
        self.assertEqual(data["translation"], "Thank you")

    def test_translate_pivot_via_english(self):
        status, data = http_json("POST", self.port, "/translate", {
            "source": "yoruba", "target": "igbo", "text": "Ẹ ṣé",
        })
        self.assertEqual(status, 200)
        self.assertTrue(data["matched"])
        self.assertEqual(data["translation"], "Daalụ")

    def test_translate_unknown_text_honest_no_match(self):
        status, data = http_json("POST", self.port, "/translate", {
            "source": "english", "target": "igbo",
            "text": "The quarterly report is due on Friday",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["source_engine"], "phrasebook (offline)")
        self.assertFalse(data["matched"])
        self.assertIsNone(data["translation"])

    def test_input_validation(self):
        cases = [
            ({"target": "pidgin", "text": "Hello"}, "missing source"),
            ({"source": "english", "text": "Hello"}, "missing target"),
            ({"source": "english", "target": "pidgin"}, "missing text"),
            ({"source": "klingon", "target": "pidgin", "text": "Hello"}, "bad source"),
            ({"source": "english", "target": "klingon", "text": "Hello"}, "bad target"),
            ({"source": "pidgin", "target": "pidgin", "text": "Hello"}, "same language"),
            ({"source": "english", "target": "pidgin", "text": "   "}, "blank text"),
            ({"source": "english", "target": "pidgin", "text": "x" * 2001}, "text too long"),
            ({"source": "english", "target": "pidgin", "text": 42}, "text not a string"),
        ]
        for body, label in cases:
            status, data = http_json("POST", self.port, "/translate", body)
            self.assertEqual(status, 400, label)
            self.assertIn("error", data, label)

    def test_malformed_json_rejected(self):
        status, data = http_json(
            "POST", self.port, "/translate", raw=b"this is not json"
        )
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_tts_honest_501_without_key(self):
        status, data = http_json("POST", self.port, "/tts", {
            "lang": "pidgin", "text": "How far?",
        })
        self.assertEqual(status, 501)
        self.assertIn("OPENAI_API_KEY", data["error"])

    def test_tts_validation(self):
        status, _ = http_json("POST", self.port, "/tts", {"lang": "klingon", "text": "hi"})
        self.assertEqual(status, 400)
        status, _ = http_json("POST", self.port, "/tts", {"lang": "pidgin", "text": ""})
        self.assertEqual(status, 400)

    def test_unknown_route_404(self):
        status, _ = http_json("GET", self.port, "/nope")
        self.assertEqual(status, 404)

    def test_ui_served(self):
        status, payload, headers = http("GET", self.port, "/")
        self.assertEqual(status, 200)
        self.assertIn(b"pidgin-llm-tools", payload)
        self.assertIn("text/html", headers.get("Content-Type", ""))


class RedactionTests(unittest.TestCase):
    def test_redact_strips_keys(self):
        self.assertNotIn("sk-abcdefgh12345678", app.redact("key is sk-abcdefgh12345678 ok"))
        self.assertNotIn(
            "supersecrettoken99",
            app.redact("Authorization: Bearer supersecrettoken99"),
        )
        self.assertNotIn(
            "hunter2hunter2", app.redact("api_key=hunter2hunter2")
        )
        self.assertEqual(app.redact("nothing secret here"), "nothing secret here")


class AIServerTests(unittest.TestCase):
    """Server WITH a (fake) key pointed at a local stub provider."""

    @classmethod
    def setUpClass(cls):
        cls.stub = ThreadingHTTPServer(("127.0.0.1", 0), StubProviderHandler)
        threading.Thread(target=cls.stub.serve_forever, daemon=True).start()
        stub_port = cls.stub.server_address[1]
        cls.server, cls.port = start_server(app.Config(env={
            "HOST": "127.0.0.1",
            "PORT": "0",
            "OPENAI_API_KEY": FAKE_KEY,
            "OPENAI_BASE_URL": f"http://127.0.0.1:{stub_port}/v1",
            "OPENAI_MODEL": "stub-model",
        }))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.stub.shutdown()

    def test_healthz_reports_ai_without_leaking_key(self):
        status, payload, _ = http("GET", self.port, "/healthz")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(payload)["ai_configured"])
        self.assertNotIn(FAKE_KEY.encode(), payload)

    def test_translate_uses_ai_and_labels_it(self):
        status, data = http_json("POST", self.port, "/translate", {
            "source": "english", "target": "yoruba", "text": "Good morning",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["source_engine"], "ai")
        self.assertEqual(data["translation"], "Stub translation")

    def test_tts_returns_audio_with_key(self):
        status, payload, headers = http("POST", self.port, "/tts", {
            "lang": "hausa", "text": "Sannu",
        })
        self.assertEqual(status, 200)
        self.assertEqual(payload, b"FAKE-AUDIO-BYTES")
        self.assertEqual(headers.get("Content-Type"), "audio/mpeg")


class ProviderFailureTests(unittest.TestCase):
    """Key set but provider unreachable: honest labelled fallback, no leak."""

    @classmethod
    def setUpClass(cls):
        cls.server, cls.port = start_server(app.Config(env={
            "HOST": "127.0.0.1",
            "PORT": "0",
            "OPENAI_API_KEY": FAKE_KEY,
            "OPENAI_BASE_URL": "http://127.0.0.1:1/v1",  # nothing listens here
            "OPENAI_MODEL": "stub-model",
        }))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_fallback_labelled_and_key_not_leaked(self):
        status, payload, _ = http("POST", self.port, "/translate", {
            "source": "english", "target": "pidgin", "text": "Thank you",
        })
        self.assertEqual(status, 200)
        self.assertNotIn(FAKE_KEY.encode(), payload)
        data = json.loads(payload)
        self.assertEqual(data["source_engine"], "phrasebook (offline)")
        self.assertTrue(data["matched"])
        self.assertIn("AI provider error", data["note"])

    def test_tts_provider_error_is_502_and_redacted(self):
        status, payload, _ = http("POST", self.port, "/tts", {
            "lang": "igbo", "text": "Ndewo",
        })
        self.assertEqual(status, 502)
        self.assertNotIn(FAKE_KEY.encode(), payload)


if __name__ == "__main__":
    unittest.main()
