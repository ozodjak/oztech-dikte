# -*- mode: python ; coding: utf-8 -*-
"""macOS .app paketi (GitHub Actions macOS runner'larında derlenir).

Modeller pakete konmaz; ilk açılışta indirilir (core/model_manager.py).
Bu ilk test derlemesinde yerel dikte (Whisper, CPU) + hızlı yazım kuralları paketlenir.
"""
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

WITH_CLEANER = os.environ.get("DIKTE_WITH_CLEANER", "") == "1"

datas = [("assets", "assets")]
datas += collect_data_files("faster_whisper", excludes=["**/__pycache__/**", "**/*.pyc"])
# keyring: API anahtarlarını macOS Anahtar Zinciri / Windows Kimlik Bilgileri'nde saklar.
try:
    datas += copy_metadata("keyring")
except Exception:
    pass
if WITH_CLEANER:
    # Apple Silicon: yerel Qwen3 4B temizleme modeli (ilk açılışta isteğe bağlı indirilir)
    for _dist in ("torch", "transformers", "tokenizers", "safetensors", "accelerate", "huggingface-hub", "numpy", "jinja2", "kernels"):
        try:
            datas += copy_metadata(_dist)
        except Exception:
            pass

hiddenimports = [
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "av",
    "sounddevice",
    "huggingface_hub",
    "tokenizers",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
    "pynput.keyboard._darwin",
    "pynput.mouse._darwin",
    "pynput._util.darwin",
    "Quartz",
    "AppKit",
    "ApplicationServices",
    "objc",
    "keyring",
    "keyring.core",
]
try:
    hiddenimports += collect_submodules("keyring.backends")
except Exception:
    pass

if WITH_CLEANER:
    hiddenimports += [
        "torch", "transformers", "accelerate", "safetensors", "jinja2", "markupsafe", "kernels",
        "transformers.models.qwen3.modeling_qwen3",
        "transformers.models.qwen3.configuration_qwen3",
        "transformers.models.qwen2.tokenization_qwen2",
        "transformers.models.qwen2.configuration_qwen2",
        "transformers.models.qwen2.modeling_qwen2",
    ]
    excludes = [
        "tkinter", "matplotlib", "pandas", "scipy", "IPython", "notebook", "pytest", "PyQt5", "PyQt6",
        "cv2", "pygame", "playwright", "torchvision", "torchaudio", "torchao", "win32com", "win32api",
        "win32con", "win32gui", "win32ui",
    ]
else:
    excludes = [
        "torch", "transformers", "accelerate", "safetensors", "tkinter", "matplotlib", "pandas",
        "scipy", "IPython", "notebook", "pytest", "PyQt5", "PyQt6", "cv2", "pygame", "playwright",
        "win32com", "win32api", "win32con", "win32gui", "win32ui",
    ]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Dikte",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Dikte",
)
app = BUNDLE(
    coll,
    name="Dikte.app",
    icon="assets/icon.icns" if os.path.exists("assets/icon.icns") else None,
    bundle_identifier="com.oztech.dikte",
    version="2.1.1",
    info_plist={
        "CFBundleDisplayName": "Dikte",
        "CFBundleName": "Dikte",
        "CFBundleShortVersionString": "2.1.1",
        "CFBundleVersion": "2.1.1",
        "NSMicrophoneUsageDescription": "Dikte, konuşmalarınızı yazıya dökmek için mikrofonu kullanır.",
        "NSAppleEventsUsageDescription": "Dikte, dikte ettiğiniz metni etkin uygulamaya yapıştırmak için Sistem Olayları'nı kullanır.",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "13.0",
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSPrincipalClass": "NSApplication",
        "NSRequiresAquaSystemAppearance": False,
    },
)

