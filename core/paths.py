"""Platformdan bağımsız uygulama yolları (Windows, macOS, Linux).

Veriler kullanıcının uygulama veri klasöründe tutulur; modeller ilk çalıştırmada
internetten bu klasöre indirilir (setup içinde model taşınmaz).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Dikte"
APP_VERSION = "2.0.0-dev"
APP_TAGLINE = "Konuş, yazıya döksün — her yerde."

FROZEN = bool(getattr(sys, "frozen", False))
_THIS_ROOT = Path(__file__).resolve().parent.parent
if FROZEN:
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR)).resolve()
else:
    APP_DIR = _THIS_ROOT
    RESOURCE_DIR = _THIS_ROOT
ROOT = RESOURCE_DIR
ASSETS_DIR = RESOURCE_DIR / "assets"
PYTHON_EXE = Path(sys.executable)
PYTHONW_EXE = PYTHON_EXE.with_name("pythonw.exe") if os.name == "nt" else PYTHON_EXE
APP_ENTRY = ROOT / "app.py"
CLEANER_MODEL_REPO = "Qwen/Qwen3-4B-Instruct-2507"


def data_dir() -> Path:
    """Kalıcı ayar/geçmiş/model klasörü. Testler DIKTE_DATA_DIR ile değiştirebilir."""
    override = os.environ.get("DIKTE_DATA_DIR")
    if override:
        base = Path(override).expanduser()
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def cache_dir() -> Path:
    override = os.environ.get("DIKTE_CACHE_DIR")
    if override:
        base = Path(override).expanduser()
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches" / APP_NAME
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_NAME / "cache"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def logs_dir() -> Path:
    d = data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Path:
    """İndirilen yerel modellerin kök klasörü."""
    override = os.environ.get("DIKTE_MODELS_DIR")
    base = Path(override).expanduser() if override else data_dir() / "models"
    base.mkdir(parents=True, exist_ok=True)
    return base


MODELS_DIR = models_dir()
MODEL_DIR = MODELS_DIR / "whisper-large-v3-turbo"
CLEANER_MODEL_DIR = MODELS_DIR / "Qwen3-4B-Instruct-2507"
