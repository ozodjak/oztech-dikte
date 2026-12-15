"""Dikte ayarları: yalnızca yerel dikte uygulamasına ait alanlar."""
from __future__ import annotations

import copy
import json
import logging
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from .paths import data_dir

log = logging.getLogger("dikte.config")

HOTKEY_CHOICES = ["Ctrl+Space", "Ctrl+Alt+D", "Ctrl+Alt+Space", "Ctrl+Shift+D", "Alt+D"]

DEFAULT_HOTKEY = "Ctrl+Alt+Space" if sys.platform == "darwin" else "Ctrl+Space"

LANGUAGES = {
    "tr": "Türkçe",
    "en": "İngilizce",
    "auto": "Otomatik algıla",
}


@dataclass
class AppConfig:
    # Dikte
    hotkey_dictation: str = DEFAULT_HOTKEY
    mic_device: str = ""                 # boş = sistem varsayılanı
    language: str = "tr"
    auto_paste: bool = True              # dikte sonrası etkin uygulamaya yapıştır
    auto_stop: bool = True               # sessizlikte kendiliğinden durdur
    silence_seconds: float = 1.6
    auto_correct: bool = True            # hızlı yerel yazım/noktalama düzeltmesi (kurallar)
    cleanup_enabled: bool = True         # yerel yapay zekâ (Qwen3 4B) ile dikte temizleme
    # API (bulut) — yerel öncelikli, yetmezse/başarısızsa API'ye geçiş
    dictation_mode: str = "auto"          # auto | local | api
    api_provider: str = "deepseek"        # deepseek | groq | openai | openrouter | custom
    api_model: str = ""                   # boş = sağlayıcının varsayılan dikte modeli
    api_base_url: str = ""                # boş = sağlayıcının varsayılan adresi
    api_fallback: bool = True             # yerel başarısızsa API'ye otomatik geç
    api_cleanup: bool = True              # temizlemeyi yerel model yoksa/başarısızsa API ile yap
    api_chat_model: str = ""              # boş = sağlayıcının varsayılan sohbet (düzeltme) modeli
    local_setup_skipped: bool = False     # ilk kurulumda "Sadece API ile başla" seçildi
    custom_vocab: str = ""               # özel adlar / terimler (virgülle)
    beep: bool = True                    # başla/bitir onay sesi
    # Uygulama
    start_with_windows: bool = False
    minimize_to_tray: bool = True
    tray_hint_shown: bool = False
    # Pencere durumu (ayarlarda gösterilmez)
    window_geometry: str = ""
    window_page: str = "dictation"

    def vocab_list(self) -> list[str]:
        raw = self.custom_vocab.replace("\n", ",").replace(";", ",")
        out: list[str] = []
        for part in raw.split(","):
            p = part.strip()
            if p and p not in out:
                out.append(p)
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        valid = {f.name for f in fields(cls)}
        clean = {k: v for k, v in (data or {}).items() if k in valid}
        cfg = cls(**clean)
        if cfg.hotkey_dictation not in HOTKEY_CHOICES:
            cfg.hotkey_dictation = DEFAULT_HOTKEY
        if cfg.language not in LANGUAGES:
            cfg.language = "tr"
        try:
            cfg.silence_seconds = max(0.6, min(5.0, float(cfg.silence_seconds)))
        except Exception:
            cfg.silence_seconds = 1.6
        if not isinstance(cfg.custom_vocab, str):
            cfg.custom_vocab = ""
        if cfg.window_page not in ("dictation", "settings"):
            cfg.window_page = "dictation"
        if cfg.dictation_mode not in ("auto", "local", "api"):
            cfg.dictation_mode = "auto"
        if cfg.api_provider not in ("deepseek", "groq", "openai", "openrouter", "custom"):
            cfg.api_provider = "deepseek"
        return cfg

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def copy(self) -> "AppConfig":
        return AppConfig.from_dict(copy.deepcopy(self.to_dict()))


class ConfigStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir() / "config.json")

    def load(self) -> AppConfig:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                return AppConfig.from_dict(data)
            except Exception as exc:
                log.warning("Ayar dosyası okunamadı (%s), varsayılanlar kullanılacak: %s", self.path, exc)
                try:
                    self.path.replace(self.path.with_suffix(".json.bak"))
                except Exception:
                    pass
        return AppConfig()

    def save(self, cfg: AppConfig, path: Path | None = None) -> None:
        target = path or self.path
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target)
