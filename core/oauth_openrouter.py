"""OpenRouter OAuth PKCE akışı (masaüstü uygulaması için).

Kullanıcı tarayıcıda OpenRouter hesabıyla giriş yapar; uygulama kullanıcının parolasını
görmeden, kullanıcıya ait bir OpenRouter API anahtarı alır. Alınan anahtar yalnızca
OpenRouter'ın STT uç noktasında kullanılır ve OS güvenli kasasında saklanmalıdır.

Akış:
1. code_verifier + code_challenge (S256) üret.
2. Tarayıcıyı https://openrouter.ai/auth?callback_url=...&code_challenge=...&code_challenge_method=S256 ile aç.
3. OpenRouter, callback_url'e ?code=... ile geri yönlendirir (yerel HTTP dinleyicisi).
4. code + code_verifier, https://openrouter.ai/api/v1/auth/keys adresine gönderilir; API anahtarı alınır.
"""
from __future__ import annotations

import base64
import hashlib
import html
import http.server
import json
import secrets
import threading
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass
from typing import Any, Callable

import requests

AUTH_URL = "https://openrouter.ai/auth"
EXCHANGE_URL = "https://openrouter.ai/api/v1/auth/keys"


class OAuthError(Exception):
    def __init__(self, message: str, *, status: int | None = None, code: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


@dataclass
class OAuthResult:
    api_key: str
    key_label: str = "Dikte"


def generate_pkce(verifier: str | None = None) -> tuple[str, str]:
    """(code_verifier, code_challenge) üretir. Challenge = base64url(SHA256(verifier)), '=' yok."""
    verifier = verifier or secrets.token_urlsafe(64)
    if not (43 <= len(verifier) <= 128):
        raise ValueError("code_verifier 43-128 karakter olmalı")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_auth_url(
    callback_url: str,
    code_challenge: str,
    *,
    key_label: str = "Dikte",
    state: str | None = None,
    auth_url: str = AUTH_URL,
) -> str:
    params: dict[str, str] = {
        "callback_url": callback_url,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "key_label": key_label,
    }
    if state:
        params["state"] = state
    return auth_url.rstrip("/") + "?" + urllib.parse.urlencode(params)


def _error_text(resp: requests.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err)
        if err:
            return str(err)
        return str(body.get("message") or "")
    except Exception:
        return (resp.text or "")[:300]


class OpenRouterOAuth:
    """Tek kullanımlık yerel callback sunucusu ile PKCE akışını yürütür."""

    def __init__(
        self,
        *,
        auth_url: str = AUTH_URL,
        exchange_url: str = EXCHANGE_URL,
        callback_host: str = "localhost",
        callback_port: int = 3000,
        callback_path: str = "",
        key_label: str = "Dikte",
        timeout: float = 180.0,
        open_browser: Callable[[str], Any] | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.auth_url = auth_url
        self.exchange_url = exchange_url
        self.callback_host = callback_host
        self.callback_port = int(callback_port)
        self.callback_path = callback_path
        self.key_label = key_label
        self.timeout = float(timeout)
        self._open_browser = open_browser or webbrowser.open
        self._session = session or requests

    def exchange_code(self, code: str, code_verifier: str) -> str:
        if not code:
            raise OAuthError("OpenRouter yetkilendirme kodu boş.", code="no_code")
        try:
            resp = self._session.post(
                self.exchange_url,
                json={"code": code, "code_verifier": code_verifier, "code_challenge_method": "S256"},
                timeout=(10.0, 30.0),
            )
        except requests.exceptions.RequestException as exc:
            raise OAuthError("OpenRouter'a bağlanılamadı. İnternet bağlantınızı kontrol edin.", code="network") from exc
        if resp.status_code != 200:
            detail = _error_text(resp)
            raise OAuthError(f"OpenRouter anahtar oluşturulamadı ({resp.status_code}){': ' + detail if detail else ''}", status=resp.status_code, code="exchange")
        try:
            body = resp.json()
        except Exception as exc:
            raise OAuthError("OpenRouter yanıtı okunamadı.", code="exchange") from exc
        key = str(body.get("key") or "").strip()
        if not key:
            raise OAuthError("OpenRouter yanıtında API anahtarı yok.", code="exchange")
        return key

    def authorize(self) -> OAuthResult:
        verifier, challenge = generate_pkce()
        state = secrets.token_urlsafe(24)
        outcome: dict[str, Any] = {}
        done = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:  # sessiz
                return

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                if self.server.expected_path and parsed.path != self.server.expected_path:  # type: ignore[attr-defined]
                    self.send_response(404)
                    self.end_headers()
                    return
                qs = urllib.parse.parse_qs(parsed.query)
                if "code" in qs:
                    returned_state = (qs.get("state") or [""])[0]
                    if returned_state and returned_state != state:
                        outcome["error"] = ("Güvenlik doğrulaması başarısız (state uyuşmuyor).", "state")
                    else:
                        outcome["code"] = qs["code"][0]
                    status = 200
                    title = "Dikte — OpenRouter bağlantısı tamamlandı"
                    msg = "Dikte'ye bağlandınız. Bu sekmeyi kapatıp uygulamaya dönebilirsiniz."
                else:
                    err = (qs.get("error") or ["yetkilendirme iptal edildi"])[0]
                    desc = (qs.get("error_description") or [""])[0]
                    outcome["error"] = (f"OpenRouter yetkilendirmesi tamamlanmadı: {err}{' — ' + desc if desc else ''}", "denied")
                    status = 400
                    title = "Dikte — OpenRouter bağlantısı iptal edildi"
                    msg = "Yetkilendirme tamamlanmadı. Bu sekmeyi kapatıp uygulamada tekrar deneyebilirsiniz."
                body = (
                    "<!doctype html><html lang='tr'><head><meta charset='utf-8'><title>" + html.escape(title) + "</title></head>"
                    "<body style='font-family:Segoe UI,Arial,sans-serif;background:#070b17;color:#eef3ff;display:flex;"
                    "align-items:center;justify-content:center;height:100vh;margin:0'><div style='max-width:520px;padding:32px;"
                    "background:#111a2e;border:1px solid #2a3a60;border-radius:18px;text-align:center'>"
                    "<h2 style='margin-top:0'>Oztech Software</h2><p style='font-size:17px'>" + html.escape(msg) + "</p></div></body></html>"
                ).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass
                finally:
                    done.set()

        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", self.callback_port), Handler)
        except OSError as exc:
            raise OAuthError(
                f"Yerel giriş portu ({self.callback_port}) kullanılamıyor. Bu portu kullanan uygulamayı kapatın veya API anahtarını elle girin.",
                code="port",
            ) from exc
        server.expected_path = self.callback_path  # type: ignore[attr-defined]
        actual_port = server.server_address[1]
        callback_url = f"http://{self.callback_host}:{actual_port}{self.callback_path}"
        auth_url = build_auth_url(callback_url, challenge, key_label=self.key_label, state=state, auth_url=self.auth_url)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            try:
                self._open_browser(auth_url)
            except Exception as exc:
                raise OAuthError(f"Tarayıcı açılamadı: {exc}", code="browser") from exc
            if not done.wait(self.timeout):
                outcome["error"] = ("OpenRouter girişi zaman aşımına uğradı. Tekrar deneyin.", "timeout")
        finally:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        if "error" in outcome:
            msg, code = outcome["error"]
            raise OAuthError(msg, code=code)
        code = outcome.get("code", "")
        key = self.exchange_code(code, verifier)
        return OAuthResult(api_key=key, key_label=self.key_label)
