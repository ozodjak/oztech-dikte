"""Dikte yönlendirici (yerel/API seçimi, temizleme) ve API metin düzeltme testleri."""
from __future__ import annotations

import unittest

from core import api_stt, router
from core.config import AppConfig


def _cfg(**kw) -> AppConfig:
    cfg = AppConfig()
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


class RouterBackendTests(unittest.TestCase):
    def test_auto_prefers_local_when_ready(self):
        cfg = _cfg(dictation_mode="auto")
        self.assertEqual(router.choose_backend(cfg, local_ready=True, api_available=True), "local")

    def test_auto_falls_back_to_api_when_local_not_ready(self):
        cfg = _cfg(dictation_mode="auto", api_fallback=True)
        self.assertEqual(router.choose_backend(cfg, local_ready=False, api_available=True), "api")

    def test_auto_respects_fallback_toggle(self):
        cfg = _cfg(dictation_mode="auto", api_fallback=False)
        self.assertIsNone(router.choose_backend(cfg, local_ready=False, api_available=True))

    def test_auto_without_api_uses_local_only(self):
        cfg = _cfg(dictation_mode="auto", api_fallback=True)
        self.assertEqual(router.choose_backend(cfg, local_ready=True, api_available=False), "local")
        self.assertIsNone(router.choose_backend(cfg, local_ready=False, api_available=False))

    def test_local_mode_never_uses_api(self):
        cfg = _cfg(dictation_mode="local", api_fallback=True)
        self.assertEqual(router.choose_backend(cfg, local_ready=True, api_available=True), "local")
        self.assertIsNone(router.choose_backend(cfg, local_ready=False, api_available=True))

    def test_api_mode_never_uses_local(self):
        cfg = _cfg(dictation_mode="api")
        self.assertEqual(router.choose_backend(cfg, local_ready=True, api_available=True), "api")
        self.assertIsNone(router.choose_backend(cfg, local_ready=True, api_available=False))

    def test_api_configured_rules(self):
        self.assertFalse(router.api_configured(_cfg(api_provider="deepseek"), ""))
        self.assertFalse(router.api_configured(_cfg(api_provider="deepseek"), "   "))
        self.assertTrue(router.api_configured(_cfg(api_provider="deepseek"), "sk-test"))
        self.assertTrue(router.api_configured(_cfg(api_provider="openrouter"), "sk-or-test"))
        # özel sağlayıcı: adres ve model zorunlu, anahtar opsiyonel
        self.assertFalse(router.api_configured(_cfg(api_provider="custom"), ""))
        self.assertFalse(router.api_configured(_cfg(api_provider="custom", api_base_url="https://x/v1"), ""))
        self.assertFalse(router.api_configured(_cfg(api_provider="custom", api_model="m1"), ""))
        self.assertTrue(router.api_configured(_cfg(api_provider="custom", api_base_url="https://x/v1", api_model="m1"), ""))
        self.assertFalse(router.api_configured(_cfg(api_provider="unknown"), "k"))


class RouterCleanupTests(unittest.TestCase):
    def test_cleanup_disabled(self):
        cfg = _cfg(cleanup_enabled=False, api_cleanup=True)
        self.assertEqual(router.cleanup_backend(cfg, local_cleaner_ready=True, api_available=True), "rules")

    def test_cleanup_local_first(self):
        cfg = _cfg(cleanup_enabled=True, api_cleanup=True, dictation_mode="auto")
        self.assertEqual(router.cleanup_backend(cfg, local_cleaner_ready=True, api_available=True), "local")

    def test_cleanup_api_when_local_missing_in_auto_and_api_modes(self):
        for mode in ("auto", "api"):
            cfg = _cfg(cleanup_enabled=True, api_cleanup=True, dictation_mode=mode)
            self.assertEqual(router.cleanup_backend(cfg, local_cleaner_ready=False, api_available=True), "api")

    def test_cleanup_never_api_in_local_mode(self):
        cfg = _cfg(cleanup_enabled=True, api_cleanup=True, dictation_mode="local")
        self.assertFalse(router.allow_api_cleanup(cfg, True))
        self.assertEqual(router.cleanup_backend(cfg, local_cleaner_ready=False, api_available=True), "rules")

    def test_cleanup_api_toggle_off(self):
        cfg = _cfg(cleanup_enabled=True, api_cleanup=False, dictation_mode="auto")
        self.assertEqual(router.cleanup_backend(cfg, local_cleaner_ready=False, api_available=True), "rules")

    def test_cleanup_rules_when_no_api(self):
        cfg = _cfg(cleanup_enabled=True, api_cleanup=True, dictation_mode="api")
        self.assertEqual(router.cleanup_backend(cfg, local_cleaner_ready=False, api_available=False), "rules")


class RouterMessagesTests(unittest.TestCase):
    def test_messages_are_actionable(self):
        msg = router.no_backend_message(_cfg(dictation_mode="api", api_provider="deepseek"), local_state="ready", api_available=False)
        self.assertIn("DeepSeek", msg)
        self.assertIn("Ayarlar", msg)
        msg_custom = router.no_backend_message(_cfg(dictation_mode="api", api_provider="custom"), local_state="error", api_available=False)
        self.assertIn("sunucu adresi", msg_custom.lower())
        msg_auto = router.no_backend_message(_cfg(dictation_mode="auto", api_fallback=True), local_state="error", api_available=False)
        self.assertIn("API", msg_auto)
        msg_auto_nofb = router.no_backend_message(_cfg(dictation_mode="auto", api_fallback=False), local_state="error", api_available=True)
        self.assertIn("kapalı", msg_auto_nofb.lower())
        msg_loading = router.no_backend_message(_cfg(dictation_mode="local"), local_state="loading", api_available=False)
        self.assertIn("hazır değil", msg_loading.lower())


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = str(self._payload)

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None, **kw):
        self.calls.append({"url": url, "headers": headers or {}, "json": json, "timeout": timeout})
        return self.response


class ApiCorrectionTests(unittest.TestCase):
    def test_default_model_and_endpoint_per_provider(self):
        session = FakeSession(FakeResponse(200, {"choices": [{"message": {"content": "Merhaba dünya."}}]}))
        out = api_stt.correct_text_api("merhaba  dünya", "deepseek", "sk-test", session=session)
        self.assertEqual(out, "Merhaba dünya.")
        call = session.calls[0]
        self.assertEqual(call["url"], "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(call["json"]["model"], "deepseek-chat")
        self.assertEqual(call["headers"]["Authorization"], "Bearer sk-test")
        self.assertEqual(call["json"]["temperature"], 0.1)

    def test_openai_compat_endpoint(self):
        session = FakeSession(FakeResponse(200, {"choices": [{"message": {"content": "Düzeltilmiş metin."}}]}))
        out = api_stt.correct_text_api("duzeltilmis metin", "groq", "gsk-test", session=session)
        self.assertEqual(out, "Düzeltilmiş metin.")
        call = session.calls[0]
        self.assertEqual(call["url"], "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(call["json"]["model"], "llama-3.1-8b-instant")

    def test_custom_model_and_base_url(self):
        session = FakeSession(FakeResponse(200, {"choices": [{"message": {"content": "Tamam."}}]}))
        out = api_stt.correct_text_api(
            "tamam", "custom", "", model="my-chat", base_url="https://example.test/v1", session=session,
        )
        self.assertEqual(out, "Tamam.")
        self.assertEqual(session.calls[0]["url"], "https://example.test/v1/chat/completions")
        self.assertEqual(session.calls[0]["json"]["model"], "my-chat")

    def test_missing_key_raises_without_request(self):
        session = FakeSession(FakeResponse(200, {}))
        with self.assertRaises(api_stt.STTError) as ctx:
            api_stt.correct_text_api("merhaba", "openai", "", session=session)
        self.assertEqual(ctx.exception.code, "no_key")
        self.assertEqual(session.calls, [])

    def test_quotes_and_unexpected_length_handling(self):
        session = FakeSession(FakeResponse(200, {"choices": [{"message": {"content": '"\u00c7ok k\u0131sa."'}}]}))
        out = api_stt.correct_text_api("cok kisa", "openai", "sk-test", session=session)
        self.assertEqual(out, "Çok kısa.")
        session = FakeSession(FakeResponse(200, {"choices": [{"message": {"content": "x" * 400}}]}))
        with self.assertRaises(api_stt.STTError) as ctx:
            api_stt.correct_text_api("Bu oldukça uzun bir dikte metnidir ve düzeltilmesi gerekir.", "openai", "sk-test", session=session)
        self.assertEqual(ctx.exception.code, "bad_response")


class HallucinationCleanupTests(unittest.TestCase):
    def test_strip_leading_altyazi_hallucination(self):
        from core import vad

        self.assertEqual(
            vad.strip_hallucination_prefix("Altyazı M.K. Hıh! Yapay zeka hakkındaki güncel bilgileri verir misin?"),
            "Hıh! Yapay zeka hakkındaki güncel bilgileri verir misin?",
        )
        self.assertEqual(vad.strip_hallucination_prefix("Altyazı: M. K. Merhaba dünya."), "Merhaba dünya.")
        self.assertEqual(vad.strip_hallucination_prefix("Çeviri ve Altyazı M.K. İzlediğiniz için teşekkürler Merhaba"), "Merhaba")
        self.assertEqual(vad.strip_hallucination_prefix("Altyazı M.K. Altyazı M.K."), "")
        # Gerçek cümle korunur
        self.assertEqual(vad.strip_hallucination_prefix("Altyazı nasıl yapılır?"), "Altyazı nasıl yapılır?")
        self.assertEqual(vad.strip_hallucination_prefix("Yapay zeka hakkında bilgi ver."), "Yapay zeka hakkında bilgi ver.")

    def test_trim_leading_silence(self):
        import numpy as np
        from core import vad

        sr = 16000
        silence = np.zeros(int(sr * 1.5), dtype=np.float32)
        t = np.arange(int(sr * 1.0), dtype=np.float32) / sr
        speech = (0.15 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        audio = np.concatenate([silence, speech])
        trimmed = vad.trim_leading_silence(audio, sr)
        self.assertLess(len(trimmed), len(audio))
        # Konuşmanın tamamı korunur (~1 sn), başında en fazla ~0.3 sn sessizlik kalır
        self.assertGreaterEqual(len(trimmed), int(sr * 1.05))
        self.assertLessEqual(len(trimmed), int(sr * 1.45))
        # Baştan konuşma varsa dokunulmaz
        immediate = np.concatenate([speech[: int(sr * 0.2)], speech])
        self.assertTrue(len(vad.trim_leading_silence(immediate, sr)) <= len(immediate))


class MacHotkeyParsingTests(unittest.TestCase):
    def test_mac_hotkey_defaults(self):
        from core.hotkeys import _MAC_MOD_FLAGS, _mac_hotkey

        # Ctrl+Alt+Space -> control|option bayrakları, space = 49
        mods, code = _mac_hotkey("Ctrl+Alt+Space")
        self.assertEqual(mods, _MAC_MOD_FLAGS["ctrl"] | _MAC_MOD_FLAGS["alt"])
        self.assertEqual(code, 49)
        self.assertEqual(_mac_hotkey("Ctrl+Space"), (_MAC_MOD_FLAGS["ctrl"], 49))
        self.assertEqual(_mac_hotkey("Ctrl+Alt+D"), (_MAC_MOD_FLAGS["ctrl"] | _MAC_MOD_FLAGS["alt"], 2))
        self.assertEqual(_mac_hotkey("Ctrl+Shift+D"), (_MAC_MOD_FLAGS["ctrl"] | _MAC_MOD_FLAGS["shift"], 2))
        self.assertEqual(_mac_hotkey("Alt+D"), (_MAC_MOD_FLAGS["alt"], 2))
        self.assertIsNone(_mac_hotkey("Ctrl"))
        self.assertIsNone(_mac_hotkey("Ctrl+Ü"))
        self.assertIsNone(_mac_hotkey(""))


class ConfigNewFieldsTests(unittest.TestCase):
    def test_api_fields_roundtrip(self):
        cfg = _cfg(
            dictation_mode="api", api_provider="openrouter", api_model="qwen/qwen3-asr-1.7b",
            api_base_url="https://example.test/v1", api_fallback=False, api_cleanup=False,
            api_chat_model="openai/gpt-4o-mini", local_setup_skipped=True,
        )
        clone = AppConfig.from_dict(cfg.to_dict())
        self.assertEqual(clone.dictation_mode, "api")
        self.assertEqual(clone.api_provider, "openrouter")
        self.assertEqual(clone.api_model, "qwen/qwen3-asr-1.7b")
        self.assertEqual(clone.api_base_url, "https://example.test/v1")
        self.assertFalse(clone.api_fallback)
        self.assertFalse(clone.api_cleanup)
        self.assertEqual(clone.api_chat_model, "openai/gpt-4o-mini")
        self.assertTrue(clone.local_setup_skipped)

    def test_invalid_values_sanitized(self):
        cfg = AppConfig.from_dict({"dictation_mode": "???", "api_provider": "yok"})
        self.assertEqual(cfg.dictation_mode, "auto")
        self.assertEqual(cfg.api_provider, "deepseek")


if __name__ == "__main__":
    unittest.main()
