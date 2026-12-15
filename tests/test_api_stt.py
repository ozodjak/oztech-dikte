"""API dikte katmanı ve OpenRouter OAuth PKCE birim testleri (tamamen yerel sahte sunucularla)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import threading
import unittest
import urllib.parse
import urllib.request
import wave
from email.parser import BytesParser
from email.policy import default as email_default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from core import api_stt
from core.api_stt import PROVIDERS, STTConfig, STTError, encode_wav_16k, transcribe_audio
from core.oauth_openrouter import OpenRouterOAuth, OAuthError, build_auth_url, generate_pkce


def parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    msg = BytesParser(policy=email_default).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
    )
    fields: dict[str, str] = {}
    files: dict[str, tuple[str, bytes]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            files[name] = (filename, payload)
        else:
            fields[name] = payload.decode("utf-8", "replace")
    return fields, files


class MockAPIHandler(BaseHTTPRequestHandler):
    requests_seen: list[dict] = []
    next_status: int = 200
    response_body: dict | None = None

    def log_message(self, fmt, *args):
        return

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length)
        fields, files = parse_multipart(self.headers.get("Content-Type", ""), body) if "multipart/form-data" in self.headers.get("Content-Type", "") else ({}, {})
        record = {
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
            "referer": self.headers.get("HTTP-Referer"),
            "title": self.headers.get("X-Title"),
            "fields": fields,
            "files": {k: (v[0], len(v[1]), v[1][:4]) for k, v in files.items()},
            "json": None,
        }
        if "application/json" in self.headers.get("Content-Type", "") and not files:
            try:
                record["json"] = json.loads(body.decode("utf-8"))
            except Exception:
                pass
        self.__class__.requests_seen.append(record)
        status = self.__class__.next_status
        payload = self.__class__.response_body
        if payload is None:
            if self.path.endswith("/tools/asr"):
                payload = {"request_id": "req-1", "text": "Merhaba dünya.", "duration_ms": 2000}
            elif "/audio/transcriptions" in self.path:
                payload = {"text": "Merhaba dünya."}
            else:
                payload = {"ok": True}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class MockServer:
    def __init__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockAPIHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    def __enter__(self):
        MockAPIHandler.requests_seen = []
        MockAPIHandler.next_status = 200
        MockAPIHandler.response_body = None
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"


class AudioAndProviderTests(unittest.TestCase):
    def test_catalog_defaults_and_endpoints(self):
        self.assertEqual(PROVIDERS["openai"].default_model, "gpt-transcribe")
        self.assertEqual(PROVIDERS["groq"].default_model, "whisper-large-v3-turbo")
        self.assertTrue(PROVIDERS["openrouter"].supports_oauth)
        self.assertEqual(PROVIDERS["deepseek"].endpoint(), "https://api.deepseek.com/v1/tools/asr")
        self.assertEqual(PROVIDERS["deepseek"].endpoint("https://api.deepseek.com/v1"), "https://api.deepseek.com/v1/tools/asr")
        self.assertEqual(PROVIDERS["groq"].endpoint(), "https://api.groq.com/openai/v1/audio/transcriptions")
        self.assertEqual(PROVIDERS["openai"].endpoint(), "https://api.openai.com/v1/audio/transcriptions")
        self.assertEqual(PROVIDERS["openrouter"].endpoint(), "https://openrouter.ai/api/v1/audio/transcriptions")
        self.assertNotIn("whisper-1", PROVIDERS["openai"].model_ids())

    def test_encode_wav_resamples_and_headers(self):
        t = np.linspace(0, 1.0, 48000, endpoint=False, dtype=np.float32)
        audio = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        wav_bytes, duration = encode_wav_16k(audio, 48000)
        self.assertAlmostEqual(duration, 1.0, places=2)
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 16000)
            self.assertAlmostEqual(wf.getnframes() / 16000.0, 1.0, delta=0.02)
        self.assertEqual(wav_bytes[:4], b"RIFF")
        self.assertLess(wav_bytes.find(b"WAVE"), 12)
        with self.assertRaises(STTError) as ctx:
            encode_wav_16k(np.zeros(16000 * 121, dtype=np.float32), 16000, max_seconds=120)
        self.assertEqual(ctx.exception.code, "too_long")


class ProviderRequestTests(unittest.TestCase):
    def setUp(self):
        self.audio = np.zeros(16000 * 2, dtype=np.float32)

    def test_deepseek_request_and_cost(self):
        with MockServer() as srv:
            cfg = STTConfig(provider="deepseek", api_key="sk-ds-test", language="tr", base_url=srv.url)
            res = transcribe_audio(self.audio, 16000, cfg)
            seen = MockAPIHandler.requests_seen[-1]
            self.assertEqual(seen["path"], "/v1/tools/asr")
            self.assertEqual(seen["authorization"], "Bearer sk-ds-test")
            self.assertIn("file", seen["files"])
            self.assertEqual(seen["files"]["file"][0], "dikte.wav")
            self.assertEqual(seen["files"]["file"][2], b"RIFF")
            self.assertNotIn("model", seen["fields"])
            self.assertNotIn("language", seen["fields"])
            self.assertEqual(res.text, "Merhaba dünya.")
            self.assertEqual(res.provider, "deepseek")
            self.assertAlmostEqual(res.list_cost_usd, 2 / 3600 * 0.116, places=6)
            self.assertAlmostEqual(res.estimated_cost_usd, 2 / 3600 * 0.058, places=6)

    def test_groq_request_fields_minimum_billing_and_language(self):
        with MockServer() as srv:
            cfg = STTConfig(provider="groq", api_key="gsk-test", model="whisper-large-v3-turbo", language="tr", base_url=srv.url + "/openai/v1")
            res = transcribe_audio(self.audio, 16000, cfg)
            seen = MockAPIHandler.requests_seen[-1]
            self.assertEqual(seen["path"], "/openai/v1/audio/transcriptions")
            self.assertEqual(seen["authorization"], "Bearer gsk-test")
            self.assertEqual(seen["fields"]["model"], "whisper-large-v3-turbo")
            self.assertEqual(seen["fields"]["language"], "tr")
            self.assertEqual(seen["fields"]["response_format"], "json")
            # 2 saniyelik ses Groq'ta 10 saniye üzerinden faturalanır
            self.assertAlmostEqual(res.estimated_cost_usd, 10 / 3600 * 0.04, places=6)
            self.assertEqual(res.text, "Merhaba dünya.")

    def test_openai_request_uses_gpt_transcribe(self):
        with MockServer() as srv:
            cfg = STTConfig(provider="openai", api_key="sk-openai-test", language="tr", base_url=srv.url + "/v1")
            res = transcribe_audio(self.audio, 16000, cfg)
            seen = MockAPIHandler.requests_seen[-1]
            self.assertEqual(seen["path"], "/v1/audio/transcriptions")
            self.assertEqual(seen["fields"]["model"], "gpt-transcribe")
            self.assertAlmostEqual(res.estimated_cost_usd, 2 / 3600 * 0.27, places=6)

    def test_openrouter_headers_and_usage_cost(self):
        with MockServer() as srv:
            MockAPIHandler.response_body = {"text": "OpenRouter yanıtı.", "usage": {"cost": 0.000123, "seconds": 2}}
            cfg = STTConfig(provider="openrouter", api_key="sk-or-test", language="auto", base_url=srv.url + "/api/v1")
            res = transcribe_audio(self.audio, 16000, cfg)
            seen = MockAPIHandler.requests_seen[-1]
            self.assertEqual(seen["path"], "/api/v1/audio/transcriptions")
            self.assertEqual(seen["authorization"], "Bearer sk-or-test")
            self.assertEqual(seen["title"], "Dikte")
            self.assertTrue(seen["referer"])
            self.assertNotIn("language", seen["fields"])  # auto -> dil ipucu gönderilmez
            self.assertEqual(res.text, "OpenRouter yanıtı.")
            self.assertAlmostEqual(res.estimated_cost_usd, 0.000123, places=6)

    def test_missing_key_and_http_errors(self):
        with self.assertRaises(STTError) as ctx:
            transcribe_audio(self.audio, 16000, STTConfig(provider="deepseek", api_key=""))
        self.assertEqual(ctx.exception.code, "no_key")
        with MockServer() as srv:
            MockAPIHandler.next_status = 401
            with self.assertRaises(STTError) as ctx:
                transcribe_audio(self.audio, 16000, STTConfig(provider="deepseek", api_key="bad", base_url=srv.url))
            self.assertEqual(ctx.exception.status, 401)
            self.assertEqual(ctx.exception.code, "auth")
            self.assertIn("API anahtarı geçersiz", ctx.exception.message)
            MockAPIHandler.next_status = 429
            with self.assertRaises(STTError) as ctx:
                transcribe_audio(self.audio, 16000, STTConfig(provider="deepseek", api_key="k", base_url=srv.url))
            self.assertTrue(ctx.exception.retryable)
            self.assertEqual(ctx.exception.code, "rate_limit")
            MockAPIHandler.next_status = 413
            with self.assertRaises(STTError) as ctx:
                transcribe_audio(self.audio, 16000, STTConfig(provider="openai", api_key="k", base_url=srv.url + "/v1"))
            self.assertEqual(ctx.exception.code, "too_large")

    def test_check_provider(self):
        with MockServer() as srv:
            ok, msg, res = api_stt.check_provider(STTConfig(provider="deepseek", api_key="k", base_url=srv.url))
            self.assertTrue(ok)
            self.assertIn("Bağlantı başarılı", msg)
            self.assertIsNotNone(res)
            MockAPIHandler.next_status = 401
            ok, msg, res = api_stt.check_provider(STTConfig(provider="deepseek", api_key="k", base_url=srv.url))
            self.assertFalse(ok)
            self.assertIn("401", msg)


class OAuthTests(unittest.TestCase):
    def test_pkce_and_auth_url(self):
        verifier, challenge = generate_pkce("a" * 64)
        expected = base64.urlsafe_b64encode(hashlib.sha256(("a" * 64).encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        self.assertEqual(challenge, expected)
        url = build_auth_url("http://localhost:3000", challenge, key_label="Dikte", state="st1", auth_url="https://openrouter.ai/auth")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["callback_url"], ["http://localhost:3000"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["code_challenge"], [challenge])
        self.assertEqual(q["key_label"], ["Dikte"])
        self.assertEqual(q["state"], ["st1"])

    def test_authorize_pkce_flow_with_fake_openrouter(self):
        captured: dict = {}

        class FakeOpenRouter(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8"))
                captured["path"] = self.path
                captured["body"] = body
                payload = json.dumps({"key": "sk-or-v1-user-key"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenRouter)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        browser_seen: dict = {}

        def fake_browser(url: str):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            browser_seen.update(q)
            callback = q["callback_url"][0]
            state = q["state"][0]
            # tarayıcı geri dönüşünü taklit et
            def hit():
                with urllib.request.urlopen(callback + "?" + urllib.parse.urlencode({"code": "auth-code-123", "state": state}), timeout=5) as r:
                    browser_seen["callback_status"] = r.status
            threading.Thread(target=hit, daemon=True).start()
            return True

        try:
            oauth = OpenRouterOAuth(
                auth_url=f"http://127.0.0.1:{port}/auth",
                exchange_url=f"http://127.0.0.1:{port}/api/v1/auth/keys",
                callback_port=0,
                open_browser=fake_browser,
                timeout=10,
            )
            result = oauth.authorize()
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(result.api_key, "sk-or-v1-user-key")
        self.assertEqual(captured["path"], "/api/v1/auth/keys")
        self.assertEqual(captured["body"]["code"], "auth-code-123")
        self.assertEqual(captured["body"]["code_challenge_method"], "S256")
        self.assertEqual(captured["body"]["code_verifier"].encode("ascii"), captured["body"]["code_verifier"].encode("ascii"))
        # exchange'e gönderilen verifier'ın challenge'ı tarayıcıya giden challenge ile eşleşmeli
        derived = base64.urlsafe_b64encode(hashlib.sha256(captured["body"]["code_verifier"].encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        self.assertEqual(derived, browser_seen["code_challenge"][0])
        self.assertEqual(browser_seen["key_label"], ["Dikte"])
        self.assertEqual(browser_seen["callback_status"], 200)

    def test_authorize_denied(self):
        def denying_browser(url: str):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            def hit():
                try:
                    urllib.request.urlopen(q["callback_url"][0] + "?" + urllib.parse.urlencode({"error": "access_denied"}), timeout=5)
                except Exception:
                    pass
            threading.Thread(target=hit, daemon=True).start()
            return True

        oauth = OpenRouterOAuth(
            auth_url="http://127.0.0.1:9/auth", exchange_url="http://127.0.0.1:9/exchange",
            callback_port=0, open_browser=denying_browser, timeout=10,
        )
        with self.assertRaises(OAuthError) as ctx:
            oauth.authorize()
        self.assertEqual(ctx.exception.code, "denied")


if __name__ == "__main__":
    unittest.main(verbosity=2)
