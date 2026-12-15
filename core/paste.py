"""Windows'a metin yapıştırma, ön plan denetimi ve otomatik başlatma kaydı."""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import time
try:
    from ctypes import wintypes
except Exception:  # Windows dışı platformlar
    import types as _types
    wintypes = _types.SimpleNamespace(WORD=ctypes.c_ushort, DWORD=ctypes.c_ulong, LONG=ctypes.c_long)
from pathlib import Path

log = logging.getLogger("dikte.paste")

user32 = ctypes.windll.user32 if sys.platform == "win32" else None

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_V = 0x56
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_ESCAPE = 0x1B
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def _key(vk: int, up: bool = False) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki.wVk = vk
    inp.ki.wScan = user32.MapVirtualKeyW(vk, 0) if user32 else 0
    inp.ki.dwFlags = KEYEVENTF_KEYUP if up else 0
    inp.ki.time = 0
    inp.ki.dwExtraInfo = 0
    return inp


def _send(*inputs: INPUT) -> None:
    if user32 is None:
        return
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        # SendInput engellenmiş olabilir (UIPI / farklı oturum); keybd_event yedeği
        for inp in inputs:
            user32.keybd_event(inp.ki.wVk, inp.ki.wScan, inp.ki.dwFlags, 0)


def send_ctrl_v() -> None:
    """Etkin uygulamaya yapıştırır: Windows/Linux'ta Ctrl+V, macOS'ta Cmd+V."""
    if sys.platform == "darwin":
        # pynput Controller'ı macOS'ta TSM/klavye düzeni çağrıları yapıyor; bunun yerine
        # doğrudan Quartz CGEvent ile Cmd+V gönderilir (Erişilebilirlik izni gerekir).
        try:
            from Quartz import (
                CGEventCreateKeyboardEvent,
                CGEventPost,
                CGEventSetFlags,
                kCGEventFlagMaskCommand,
                kCGHIDEventTap,
            )

            vk_v = 0x09
            for is_down in (True, False):
                ev = CGEventCreateKeyboardEvent(None, vk_v, is_down)
                CGEventSetFlags(ev, kCGEventFlagMaskCommand)
                CGEventPost(kCGHIDEventTap, ev)
                time.sleep(0.02)
        except Exception as exc:
            log.warning("Cmd+V gönderilemedi (Erişilebilirlik izni gerekli olabilir): %s", exc)
        return
    if user32 is None:
        return
    _send(_key(VK_CONTROL), _key(VK_V))
    time.sleep(0.03)
    _send(_key(VK_V, True), _key(VK_CONTROL, True))


def release_modifiers() -> None:
    """Hotkey sonrası takılı kalmış olabilecek değiştirici tuşları bırakır."""
    if user32 is None:
        return
    for vk in (VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN):
        try:
            if user32.GetAsyncKeyState(vk) & 0x8000:
                user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0), KEYEVENTF_KEYUP, 0)
        except Exception:
            pass


def foreground_is_current_process() -> bool:
    """Etkin pencerenin bu uygulamaya mı ait olduğunu söyler."""
    if sys.platform == "darwin":
        try:
            from AppKit import NSWorkspace
            app = NSWorkspace.sharedWorkspace().frontmostApplication()
            return int(app.processIdentifier()) == os.getpid()
        except Exception:
            return False
    if user32 is None:
        return False
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) == os.getpid()
    except Exception:
        return False


def is_elevated_foreground() -> bool:
    """Etkin pencerenin yönetici olarak çalışıp çalışmadığını (kaba bir tahminle) kontrol eder."""
    # Bu düzeyde güvenilir tespit için tam token sorgusu gerekir; yapıştırma başarısız
    # olursa kullanıcıya bilgi vermek yeterli olduğundan burada her zaman False dönülür.
    return False


# --------------------------------------------------------------------------- otomatik başlatma
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "Dikte"


def _autostart_command() -> str:
    from .paths import APP_ENTRY, FROZEN, PYTHONW_EXE, PYTHON_EXE

    if FROZEN:
        # Paketlenmiş exe: doğrudan Dikte.exe --minimized
        return f'"{Path(sys.executable).resolve()}" --minimized'
    exe = PYTHONW_EXE if PYTHONW_EXE.exists() else PYTHON_EXE
    return f'"{exe}" "{APP_ENTRY}" --minimized'


_MAC_AGENT = "com.oztech.dikte.plist"


def _mac_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / _MAC_AGENT


def _set_autostart_macos(enabled: bool) -> bool:
    import plistlib
    path = _mac_agent_path()
    try:
        if not enabled:
            path.unlink(missing_ok=True)
            return True
        path.parent.mkdir(parents=True, exist_ok=True)
        if getattr(sys, "frozen", False):
            args = [str(Path(sys.executable).resolve()), "--minimized"]
        else:
            args = [sys.executable, str(Path(__file__).resolve().parent.parent / "app.py"), "--minimized"]
        data = {
            "Label": "com.oztech.dikte",
            "ProgramArguments": args,
            "RunAtLoad": True,
            "ProcessType": "Interactive",
        }
        with open(path, "wb") as fh:
            plistlib.dump(data, fh)
        return True
    except Exception as exc:
        log.warning("macOS otomatik başlatma ayarlanamadı: %s", exc)
        return False


def set_autostart(enabled: bool) -> bool:
    if sys.platform == "darwin":
        return _set_autostart_macos(enabled)
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, _autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, _RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except Exception as exc:
        log.warning("Otomatik başlatma ayarlanamadı: %s", exc)
        return False


def get_autostart_value() -> str | None:
    """HKCU\\Run altındaki 'Dikte' değerinin ham içeriği (yoksa None). Testlerin mevcut değeri bozmaması için."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _RUN_VALUE)
            return str(value) if value else ""
    except FileNotFoundError:
        return None
    except Exception:
        return None


def restore_autostart_value(value: str | None) -> None:
    """Otomatik başlatma kaydını daha önceki ham değerine döndürür (None = değeri sil)."""
    if sys.platform != "win32":
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if value is None:
                try:
                    winreg.DeleteValue(key, _RUN_VALUE)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, value)
    except Exception as exc:
        log.warning("Otomatik başlatma kaydı geri yüklenemedi: %s", exc)


def is_autostart_enabled() -> bool:
    if sys.platform == "darwin":
        return _mac_agent_path().is_file()
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _RUN_VALUE)
            return bool(value)
    except FileNotFoundError:
        return False
    except Exception:
        return False
