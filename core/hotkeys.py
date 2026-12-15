"""Windows global kısayolları (RegisterHotKey) — uygulama arka planda olsa da çalışır."""
from __future__ import annotations

import ctypes
import logging
import sys
try:
    from ctypes import wintypes
except Exception:  # Windows dışı platformlar
    import types as _types
    wintypes = _types.SimpleNamespace(WORD=ctypes.c_ushort, DWORD=ctypes.c_ulong, LONG=ctypes.c_long)

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

log = logging.getLogger("dikte.hotkeys")

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_CODES: dict[str, int] = {chr(c): c for c in range(ord("A"), ord("Z") + 1)}
VK_CODES.update({str(d): ord(str(d)) for d in range(10)})
VK_CODES.update({f"F{i}": 0x6F + i for i in range(1, 25)})
VK_CODES.update({"SPACE": 0x20, "TAB": 0x09, "ESC": 0x1B, "ESCAPE": 0x1B, "ENTER": 0x0D, "INSERT": 0x2D, "DELETE": 0x2E})

MODIFIER_NAMES = {
    "ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "windows": "Win",
}


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """'Ctrl+Space' → (modifiers, vk). Geçersizse None."""
    parts = [p.strip() for p in (spec or "").split("+") if p.strip()]
    if not parts:
        return None
    mods = 0
    vk: int | None = None
    for part in parts:
        low = part.lower()
        if low in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif low == "alt":
            mods |= MOD_ALT
        elif low == "shift":
            mods |= MOD_SHIFT
        elif low in ("win", "windows"):
            mods |= MOD_WIN
        else:
            code = VK_CODES.get(part.upper())
            if code is None:
                return None
            vk = code
    if vk is None:
        return None
    return mods, vk


class _NativeFilter(QAbstractNativeEventFilter):
    """Qt'nin yerel Windows mesajlarını HotkeyManager'a ileten ince süzgeç.

    QObject ile QAbstractNativeEventFilter'ı aynı sınıfta çoklu kalıtımla birleştirmek
    kapanış sırasında sanal çağrı sorunlarına yol açabildiği için ayrı bir nesne kullanılır.
    """

    def __init__(self, handler) -> None:
        super().__init__()
        self._handler = handler

    def nativeEventFilter(self, event_type, message):  # noqa: N802 (Qt API)
        return self._handler(event_type, message)


class HotkeyManager(QObject):
    """Kayıtlı kısayol basıldığında `activated` sinyalini yayınlar (ana iş parçacığında)."""

    activated = Signal(str)

    def __init__(self, app, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app = app
        self._ids: dict[int, str] = {}
        self._specs: dict[str, tuple[int, int]] = {}
        self._next_id = 0x4449  # 'DI'
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None
        self._filter: _NativeFilter | None = None
        if self._user32 is not None:
            self._filter = _NativeFilter(self._native_event)
            self._app.installNativeEventFilter(self._filter)

    def register(self, name: str, spec: str) -> bool:
        if self._user32 is None:
            return False
        parsed = parse_hotkey(spec)
        if parsed is None:
            log.warning("Geçersiz kısayol: %s", spec)
            return False
        # aynı kombinasyon iki isimle kayıtlıysa önce kaldır
        for other, other_spec in list(self._specs.items()):
            if other_spec == parsed and other != name:
                self.unregister(other)
        if name in self._specs:
            self.unregister(name)
        self._next_id += 1
        hk_id = self._next_id
        mods, vk = parsed
        ok = bool(self._user32.RegisterHotKey(None, hk_id, mods | MOD_NOREPEAT, vk))
        if not ok:
            err = ctypes.windll.kernel32.GetLastError()
            log.warning("Kısayol kaydedilemedi (%s = %s): Windows hatası %s", name, spec, err)
            return False
        self._ids[hk_id] = name
        self._specs[name] = parsed
        log.info("Kısayol kaydedildi: %s = %s", name, spec)
        return True

    def unregister(self, name: str) -> None:
        if self._user32 is None:
            return
        for hk_id, n in list(self._ids.items()):
            if n == name:
                self._user32.UnregisterHotKey(None, hk_id)
                self._ids.pop(hk_id, None)
        self._specs.pop(name, None)

    def unregister_all(self) -> None:
        if self._user32 is None:
            return
        for hk_id in list(self._ids):
            try:
                self._user32.UnregisterHotKey(None, hk_id)
            except Exception:
                pass
        self._ids.clear()
        self._specs.clear()

    def _native_event(self, event_type, message):
        if self._user32 is None:
            return False, 0
        try:
            if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    name = self._ids.get(int(msg.wParam))
                    if name:
                        self.activated.emit(name)
                        return True, 0
        except Exception as exc:  # pragma: no cover
            log.debug("Hotkey mesajı işlenemedi: %s", exc)
        return False, 0

    def detach(self) -> None:
        """Kapanışta kısayolları bırakır ve yerel mesaj süzgecini Qt'den ayırır."""
        try:
            self.unregister_all()
        except Exception:
            pass
        if self._filter is not None and self._app is not None:
            try:
                self._app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
            self._filter = None
        self._user32 = None


# =========================================================================== macOS / Linux desteği (pynput)
# Windows dışındaki platformlarda küresel kısayollar pynput ile dinlenir.
# macOS'ta Sistem Ayarları → Gizlilik ve Güvenlik → Erişilebilirlik / Giriş İzleme izni gerekir.

def _pynput_hotkey(spec: str) -> str | None:
    parts = [x.strip() for x in (spec or "").split("+") if x.strip()]
    if not parts:
        return None
    out: list[str] = []
    for part in parts:
        low = part.lower()
        if low in ("ctrl", "control"):
            out.append("<ctrl>")
        elif low in ("alt", "option"):
            out.append("<alt>")
        elif low == "shift":
            out.append("<shift>")
        elif low in ("win", "cmd", "command"):
            out.append("<cmd>")
        elif low == "space":
            out.append("<space>")
        elif len(part) == 1 and part.isalnum():
            out.append(low)
        elif low.startswith("f") and low[1:].isdigit():
            out.append(f"<{low}>")
        else:
            return None
    return "+".join(out)


# =========================================================================== macOS (AppKit NSEvent)
# macOS 26 (Tahoe) üzerinde pynput'un klavye dinleyicisi kendi arka plan iş parçacığında
# HIToolbox/TSM (TSMGetInputSourceProperty) çağırdığı için uygulama SIGTRAP ile çöküyordu
# ("dispatch_assert_queue_fail"). Bu yüzden macOS'ta kısayollar pynput yerine ana iş
# parçacığındaki AppKit küresel/yerel NSEvent izleyicileriyle dinlenir.

# ANSI sanal tuş kodları (Carbon/Quartz kVK_*)
_MAC_KEYCODES: dict[str, int] = {
    "A": 0, "S": 1, "D": 2, "F": 3, "H": 4, "G": 5, "Z": 6, "X": 7, "C": 8, "V": 9,
    "B": 11, "Q": 12, "W": 13, "E": 14, "R": 15, "Y": 16, "T": 17, "1": 18, "2": 19,
    "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "O": 31,
    "U": 32, "I": 34, "P": 35, "L": 37, "J": 38, "K": 40, "N": 45, "M": 46,
    "SPACE": 49, "TAB": 48, "ESC": 53, "ESCAPE": 53, "ENTER": 36, "RETURN": 36, "DELETE": 51,
    "F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96, "F6": 97, "F7": 98, "F8": 100,
    "F9": 101, "F10": 109, "F11": 103, "F12": 111,
}
_MAC_MOD_FLAGS: dict[str, int] = {
    "ctrl": 1 << 18, "control": 1 << 18,
    "alt": 1 << 19, "option": 1 << 19,
    "shift": 1 << 17,
    "cmd": 1 << 20, "command": 1 << 20, "win": 1 << 20, "windows": 1 << 20,
}
_MAC_MOD_MASK = (1 << 18) | (1 << 19) | (1 << 17) | (1 << 20)
_NSEVENT_KEYDOWN_MASK = 1 << 10


def _mac_hotkey(spec: str) -> tuple[int, int] | None:
    """'Ctrl+Alt+Space' → (NSEvent modifier bayrakları, sanal tuş kodu)."""
    parts = [x.strip() for x in (spec or "").split("+") if x.strip()]
    if not parts:
        return None
    mods = 0
    keycode: int | None = None
    for part in parts:
        low = part.lower()
        if low in _MAC_MOD_FLAGS:
            mods |= _MAC_MOD_FLAGS[low]
        else:
            code = _MAC_KEYCODES.get(part.upper())
            if code is None:
                return None
            keycode = code
    if keycode is None:
        return None
    return mods, keycode


def _mac_accessibility_trusted() -> bool:
    try:
        from ApplicationServices import AXIsProcessTrusted

        return bool(AXIsProcessTrusted())
    except Exception:
        return True


if sys.platform == "darwin":
    class HotkeyManager(QObject):  # type: ignore[no-redef]
        """macOS küresel kısayol yöneticisi (AppKit NSEvent izleyicileri, ana iş parçacığı)."""

        activated = Signal(str)

        def __init__(self, app=None, parent: QObject | None = None) -> None:
            super().__init__(parent)
            self._app = app
            self._specs: dict[str, tuple[int, int]] = {}
            self._by_combo: dict[tuple[int, int], str] = {}
            self._global_monitor = None
            self._local_monitor = None
            self._on_global = None
            self._on_local = None

        def _stop_monitors(self) -> None:
            try:
                if self._global_monitor is not None or self._local_monitor is not None:
                    from AppKit import NSEvent

                    for mon in (self._global_monitor, self._local_monitor):
                        if mon is not None:
                            try:
                                NSEvent.removeMonitor_(mon)
                            except Exception:
                                pass
            except Exception:
                pass
            self._global_monitor = None
            self._local_monitor = None
            self._on_global = None
            self._on_local = None

        def _match(self, event) -> str | None:
            try:
                if event.isARepeat():
                    return None
                flags = int(event.modifierFlags()) & _MAC_MOD_MASK
                code = int(event.keyCode())
                return self._by_combo.get((flags, code))
            except Exception:
                return None

        def _start_monitors(self) -> bool:
            self._stop_monitors()
            if not self._specs:
                return True
            try:
                from AppKit import NSEvent
            except Exception as exc:
                log.warning("AppKit kullanılamıyor; küresel kısayol kurulamadı: %s", exc)
                return False
            self._by_combo = {combo: name for name, combo in self._specs.items()}

            def on_global(event) -> None:
                name = self._match(event)
                if name:
                    log.info("Kısayol tetiklendi (global): %s", name)
                    self.activated.emit(name)

            def on_local(event):
                name = self._match(event)
                if name:
                    log.info("Kısayol tetiklendi (yerel): %s", name)
                    self.activated.emit(name)
                    return None  # kısayol tuşunu tüket (metin alanına boşluk yazılmasın)
                return event

            self._on_global = on_global
            self._on_local = on_local
            try:
                self._global_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(_NSEVENT_KEYDOWN_MASK, on_global)
                self._local_monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(_NSEVENT_KEYDOWN_MASK, on_local)
                return True
            except Exception as exc:
                log.warning("macOS kısayol dinleyicisi başlatılamadı: %s", exc)
                self._stop_monitors()
                return False

        def register(self, name: str, spec: str) -> bool:
            parsed = _mac_hotkey(spec)
            if parsed is None:
                log.warning("Geçersiz kısayol: %s", spec)
                return False
            self._specs[name] = parsed
            ok = self._start_monitors()
            if not ok:
                self._specs.pop(name, None)
                return False
            if not _mac_accessibility_trusted():
                log.warning(
                    "Erişilebilirlik izni yok: küresel kısayol (%s) çalışmayabilir. Sistem Ayarları → Gizlilik ve Güvenlik → Erişilebilirlik.",
                    spec,
                )
                return False
            log.info("Kısayol kaydedildi: %s = %s (macOS NSEvent)", name, spec)
            return True

        def unregister(self, name: str) -> None:
            self._specs.pop(name, None)
            self._start_monitors()

        def unregister_all(self) -> None:
            self._specs.clear()
            self._stop_monitors()

        def detach(self) -> None:
            self.unregister_all()


if sys.platform != "win32" and sys.platform != "darwin":
    class HotkeyManager(QObject):  # type: ignore[no-redef]
        """Linux (X11) küresel kısayol yöneticisi (pynput)."""

        activated = Signal(str)

        def __init__(self, app=None, parent: QObject | None = None) -> None:
            super().__init__(parent)
            self._specs: dict[str, str] = {}
            self._listener = None

        def _stop_listener(self) -> None:
            if self._listener is not None:
                try:
                    self._listener.stop()
                except Exception:
                    pass
                self._listener = None

        def _start_listener(self) -> bool:
            self._stop_listener()
            if not self._specs:
                return True
            try:
                from pynput import keyboard
            except Exception as exc:
                log.warning("pynput kurulu değil; küresel kısayol kullanılamıyor: %s", exc)
                return False
            mapping = {}
            for name, spec in self._specs.items():
                hk = _pynput_hotkey(spec)
                if hk:
                    mapping[hk] = (lambda n=name: self.activated.emit(n))
            if not mapping:
                return False
            try:
                listener = keyboard.GlobalHotKeys(mapping)
                listener.daemon = True
                listener.start()
                self._listener = listener
                return True
            except Exception as exc:
                log.warning("Küresel kısayol dinleyicisi başlatılamadı: %s", exc)
                return False

        def register(self, name: str, spec: str) -> bool:
            parsed = _pynput_hotkey(spec)
            if parsed is None:
                log.warning("Geçersiz kısayol: %s", spec)
                return False
            self._specs[name] = spec
            ok = self._start_listener()
            if not ok:
                self._specs.pop(name, None)
            return ok

        def unregister(self, name: str) -> None:
            self._specs.pop(name, None)
            self._start_listener()

        def unregister_all(self) -> None:
            self._specs.clear()
            self._stop_listener()

        def detach(self) -> None:
            self.unregister_all()
