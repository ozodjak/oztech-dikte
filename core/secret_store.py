"""API anahtarlarını işletim sisteminin güvenli kasasında saklar (macOS Keychain, Windows Credential Locker, Linux Secret Service)."""
from __future__ import annotations

import logging

log = logging.getLogger("dikte.secrets")
SERVICE = "Dikte"


def get_api_key(provider: str) -> str:
    try:
        import keyring

        return keyring.get_password(SERVICE, provider) or ""
    except Exception as exc:
        log.debug("Anahtar okunamadı (%s): %s", provider, exc)
        return ""


def set_api_key(provider: str, key: str) -> bool:
    key = (key or "").strip()
    try:
        import keyring

        if not key:
            try:
                keyring.delete_password(SERVICE, provider)
            except Exception:
                pass
            return True
        keyring.set_password(SERVICE, provider, key)
        return True
    except Exception as exc:
        log.warning("API anahtarı güvenli kasaya yazılamadı: %s", exc)
        return False


def has_api_key(provider: str) -> bool:
    return bool(get_api_key(provider))
