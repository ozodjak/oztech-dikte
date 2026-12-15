"""Dikte yönlendiricisi: yerel model mi, API mi, yoksa yalnızca kurallar mı kullanılacak?

Kurallar (kullanıcıya görünen mantık):

- ``dictation_mode == "auto"``  : Yerel model hazırsa yerel kullanılır. Yerel model
  yoksa/hazır değilse veya başarısız olursa ve ``api_fallback`` açık + API yapılandırılmışsa
  API'ye geçilir.
- ``dictation_mode == "local"`` : Yalnızca yerel model. Ses hiçbir zaman dışarı çıkmaz;
  API yedekleme ve API ile temizleme kullanılmaz.
- ``dictation_mode == "api"``   : Yalnızca API. Yerel model hiç kullanılmaz.

Temizleme (dikte sonrası):
- Yerel Qwen3 hazırsa yerel,
- değilse ve mod "local" değilse + ``api_cleanup`` açıksa sağlayıcının sohbet modeliyle API,
- aksi halde hızlı yazım kuralları.
"""
from __future__ import annotations

from . import api_stt
from .config import AppConfig

MODE_LABELS: dict[str, str] = {
    "auto": "Otomatik (yerel öncelikli, gerekirse API)",
    "local": "Yalnızca yerel (çevrimdışı)",
    "api": "Yalnızca API (bulut)",
}

PROVIDER_ORDER: list[str] = ["deepseek", "groq", "openai", "openrouter", "custom"]


def api_configured(cfg: AppConfig, api_key: str) -> bool:
    """Seçili API sağlayıcısı dikte için kullanılabilir mi? (anahtar/adres/model kontrolleri)"""
    spec = api_stt.PROVIDERS.get(cfg.api_provider)
    if spec is None:
        return False
    if spec.needs_key and not (api_key or "").strip():
        return False
    if spec.id == "custom":
        base = (cfg.api_base_url or "").strip()
        model = (cfg.api_model or "").strip()
        return bool(base and model)
    return True


def choose_backend(cfg: AppConfig, *, local_ready: bool, api_available: bool) -> str | None:
    """Dikte için 'local' | 'api' | None döndürür."""
    mode = cfg.dictation_mode
    if mode == "api":
        return "api" if api_available else None
    if mode == "local":
        return "local" if local_ready else None
    # auto
    if local_ready:
        return "local"
    if cfg.api_fallback and api_available:
        return "api"
    return None


def allow_api_cleanup(cfg: AppConfig, api_available: bool) -> bool:
    return bool(api_available and cfg.api_cleanup and cfg.dictation_mode != "local")


def cleanup_backend(cfg: AppConfig, *, local_cleaner_ready: bool, api_available: bool) -> str:
    """'local' | 'api' | 'rules' döndürür."""
    if not cfg.cleanup_enabled:
        return "rules"
    if local_cleaner_ready:
        return "local"
    if allow_api_cleanup(cfg, api_available):
        return "api"
    return "rules"


def no_backend_message(cfg: AppConfig, *, local_state: str, api_available: bool) -> str:
    """Hiçbir dikte motoru kullanılamıyorsa kullanıcıya gösterilecek açıklama."""
    mode = cfg.dictation_mode
    if mode == "api":
        spec = api_stt.PROVIDERS.get(cfg.api_provider)
        label = spec.label if spec else cfg.api_provider
        if spec is not None and spec.id == "custom":
            return "API modu için özel sağlayıcının sunucu adresi ve modeli girilmemiş. Ayarlar → API bölümünü doldurun."
        return f"API modu için {label} anahtarı girilmemiş. Ayarlar → API bölümünden anahtarı kaydedin."
    if mode == "local":
        if local_state in ("loading", "idle"):
            return "Yerel konuşma modeli henüz hazır değil; birkaç saniye sonra tekrar deneyin."
        return "Yerel konuşma modeli yüklenemedi. Ayarlar'dan API'yi yapılandırabilir veya uygulamayı model indirerek yeniden başlatabilirsiniz."
    # auto
    if api_available and not cfg.api_fallback:
        return "Yerel konuşma modeli hazır değil ve 'API'ye otomatik geçiş' kapalı. Ayarlar → API bölümünden yedeklemeyi açın."
    if local_state in ("loading", "idle"):
        return "Yerel konuşma modeli yükleniyor; birkaç saniye içinde tekrar deneyin veya Ayarlar'dan API'yi yapılandırın."
    return "Yerel konuşma modeli yüklenemedi ve API yapılandırılmamış. Ayarlar → API bölümünden bir sağlayıcı ve anahtar girin."
