"""Dikte — Windows için sistem geneli, tamamen yerel Türkçe dikte uygulaması.

Kullanım:
    pythonw app.py              # normal başlat
    pythonw app.py --minimized  # yalnızca sistem tepsisi + kısayol
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Proje kökünü içe aktarma yoluna ekle (kısayoldan başlatıldığında da çalışsın)
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _setup_logging() -> None:
    try:
        from core.paths import logs_dir

        log_path = logs_dir() / "dikte.log"
        handlers: list[logging.Handler] = [RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
        if sys.stderr is not None:
            handlers.append(logging.StreamHandler(sys.stderr))
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
            handlers=handlers,
            force=True,
        )
    except Exception:
        logging.basicConfig(level=logging.INFO)


def _hard_exit(code: int) -> None:
    """Günlükleri kapatıp süreci doğrudan sonlandırır.

    PyInstaller + torch/Qt bileşiminde normal Python kapanışı sırasında yerel kütüphane
    sonlandırma çakışması (0xC0000409) görülebildiği için tüm temizlik bittikten sonra
    bu yol kullanılır.
    """
    try:
        logging.shutdown()
    except Exception:
        pass
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()
        except Exception:
            pass
    os._exit(int(code))


def _install_excepthook() -> None:
    log = logging.getLogger("dikte.app")

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("Yakalanmamış hata", exc_info=(exc_type, exc, tb))

    sys.excepthook = hook


class SingleInstance:
    """Aynı anda tek kopya çalışmasını sağlar; ikinci başlatma mevcut pencereyi öne getirir."""

    def __init__(self, key: str = "Dikte-SingleInstance-v1") -> None:
        self.key = key
        self.server = None
        self._on_show = None

    def set_show_callback(self, callback) -> None:
        self._on_show = callback

    def acquire(self) -> bool:
        from PySide6.QtCore import QTimer
        from PySide6.QtNetwork import QLocalServer, QLocalSocket

        sock = QLocalSocket()
        sock.connectToServer(self.key)
        if sock.waitForConnected(250):
            try:
                sock.write(b"show")
                sock.flush()
                sock.waitForBytesWritten(300)
                sock.disconnectFromServer()
            except Exception:
                pass
            return False
        QLocalServer.removeServer(self.key)
        server = QLocalServer()
        if not server.listen(self.key):
            logging.getLogger("dikte.app").warning("Tek örnek sunucusu dinlenemedi: %s", server.errorString())
            return True
        self.server = server

        def on_connection() -> None:
            while server.hasPendingConnections():
                conn = server.nextPendingConnection()
                try:
                    conn.waitForReadyRead(150)
                    conn.readAll()
                except Exception:
                    pass
                conn.disconnectFromServer()
                conn.deleteLater()
                if self._on_show is not None:
                    QTimer.singleShot(0, self._on_show)

        server.newConnection.connect(on_connection)
        return True


def _run_smoke_test(audio_path: str, out_path: str) -> int:
    """GUI açmadan çekirdek hattı dener: ses dosyası → VAD → Whisper → kurallar → yerel temizleme.

    Özellikle paketlenmiş Dikte.exe içinde modellerin/kütüphanelerin doğru çalıştığını doğrulamak için:
        Dikte.exe --smoke-test ses.mp3 --smoke-out sonuc.json
    """
    import json
    import time
    import traceback

    log = logging.getLogger("dikte.smoke")
    result: dict = {"ok": False}
    try:
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        from PySide6.QtCore import QCoreApplication

        _app = QCoreApplication.instance() or QCoreApplication([])
        from core import corrector, vad
        from core.cleaner import CleanerEngine
        from core.config import AppConfig
        from core.transcriber import WhisperEngine
        from faster_whisper.audio import decode_audio

        t_all = time.time()
        audio = decode_audio(audio_path, sampling_rate=48000).astype("float32")
        result["audio_seconds"] = round(len(audio) / 48000.0, 2)
        has_voice, stats = vad.has_speech(audio, 48000)
        result["vad"] = {"has_speech": bool(has_voice), **{k: round(float(v), 2) for k, v in stats.items()}}
        cfg = AppConfig()
        cfg.cleanup_enabled = True
        cfg.auto_correct = True
        vocab = cfg.vocab_list()

        engine = WhisperEngine()
        t0 = time.time()
        engine.start_loading()
        while not engine.is_ready and engine.state != "error" and time.time() - t0 < 90:
            time.sleep(0.05)
        result["whisper"] = {"state": engine.state, "device": engine.device, "error": engine.error, "load_seconds": round(time.time() - t0, 2)}
        if not engine.is_ready:
            raise RuntimeError(f"Whisper yüklenemedi: {engine.error}")
        t0 = time.time()
        raw = engine.transcribe(audio, 48000, language="tr", vocab=vocab) if has_voice else ""
        result["transcribe_seconds"] = round(time.time() - t0, 2)
        result["raw"] = raw
        rule_text, _ = corrector.apply_rules(raw, vocab)
        rule_text = " ".join((rule_text or "").split()) or raw
        result["rules"] = rule_text

        cleaner = CleanerEngine()
        t0 = time.time()
        cleaner.start_loading()
        while not cleaner.is_ready and cleaner.state != "error" and time.time() - t0 < 150:
            time.sleep(0.05)
        result["cleaner"] = {"state": cleaner.state, "device": cleaner.device, "error": cleaner.error, "load_seconds": round(time.time() - t0, 2)}
        if not cleaner.is_ready:
            raise RuntimeError(f"Temizleyici yüklenemedi: {cleaner.error}")
        t0 = time.time()
        cleaned = cleaner.clean(rule_text, vocab)
        result["clean_seconds"] = round(time.time() - t0, 2)
        result["cleaned"] = cleaned
        result["total_seconds"] = round(time.time() - t_all, 2)
        result["frozen"] = bool(getattr(sys, "frozen", False))
        result["exe"] = sys.executable
        result["ok"] = bool(cleaned)
        cleaner.unload()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()
        log.exception("Smoke test hatası")
    try:
        Path(out_path).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        log.exception("Smoke test sonucu yazılamadı: %s", out_path)
    log.info("Smoke test sonucu: ok=%s sure=%s sn", result.get("ok"), result.get("total_seconds"))
    _hard_exit(0 if result.get("ok") else 1)


def main() -> int:
    start_minimized = "--minimized" in sys.argv[1:]
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    _setup_logging()
    _install_excepthook()
    log = logging.getLogger("dikte.app")

    # Tanılama: Dikte.exe --smoke-test <ses dosyası> --smoke-out <json>
    if "--smoke-test" in sys.argv:
        try:
            audio_path = sys.argv[sys.argv.index("--smoke-test") + 1]
            out_path = sys.argv[sys.argv.index("--smoke-out") + 1] if "--smoke-out" in sys.argv else str(Path(audio_path).with_suffix(".dikte-smoke.json"))
        except Exception:
            log.error("Kullanım: Dikte.exe --smoke-test <ses dosyası> [--smoke-out <json>]")
            return 2
        return _run_smoke_test(audio_path, out_path)

    log.info("Dikte başlatılıyor (minimized=%s, frozen=%s, exe=%s)", start_minimized, getattr(sys, "frozen", False), sys.executable)

    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Oztech.Dikte.1")
        except Exception:
            pass

    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QApplication

    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName("Dikte")
    app.setApplicationDisplayName("Dikte")
    app.setOrganizationName("Oztech")
    app.setQuitOnLastWindowClosed(False)

    from ui import icons, theme

    app.setWindowIcon(icons.logo_icon())
    theme.pick_fonts(app)
    app.setStyleSheet(theme.build_stylesheet())

    single = SingleInstance()
    if not single.acquire():
        log.info("Dikte zaten çalışıyor; mevcut pencere öne getiriliyor.")
        return 0

    from core.audio import AudioRecorder
    from core.cleaner import CleanerEngine
    from core.config import ConfigStore
    from core.hotkeys import HotkeyManager
    from core.storage import HistoryStore
    from core.transcriber import WhisperEngine
    from ui.main_window import MainWindow
    from ui.overlay import OverlayWindow

    from core.model_manager import CLEANER_PACK, WHISPER_PACK
    from core.paths import models_dir

    # İlk kurulum: modeller setup'a gömülü değildir; eksikse internetten indirilir.
    if not WHISPER_PACK.is_installed(models_dir()):
        from PySide6.QtWidgets import QDialog
        from ui.setup_dialog import ModelSetupDialog

        dlg = ModelSetupDialog()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            log.info("İlk kurulum kullanıcı tarafından iptal edildi.")
            _hard_exit(0)
    if not WHISPER_PACK.is_installed(models_dir()):
        log.error("Whisper modeli bulunamadı; uygulama başlatılamıyor.")
        _hard_exit(1)

    config_store = ConfigStore()
    cfg = config_store.load()
    if not CLEANER_PACK.is_installed(models_dir()):
        cfg.cleanup_enabled = False   # yerel temizleme modeli yoksa hızlı kurallar kullanılır
    history_store = HistoryStore()
    engine = WhisperEngine()
    cleaner = CleanerEngine()
    recorder = AudioRecorder()
    overlay = OverlayWindow()
    hotkeys = HotkeyManager(app)

    window = MainWindow(
        cfg, config_store, history_store, engine, recorder, overlay, hotkeys, cleaner,
        start_minimized=start_minimized,
    )
    single.set_show_callback(lambda: window._show_window())

    def on_about_to_quit() -> None:
        try:
            window.shutdown()
        except Exception as exc:
            log.warning("Kapanış temizliği sırasında: %s", exc)

    app.aboutToQuit.connect(on_about_to_quit)

    # Konuşma modelini arka planda yükle (arayüz açılır açılmaz hazır olsun)
    QTimer.singleShot(60, engine.start_loading)

    code = app.exec()
    log.info("Dikte kapatıldı (kod=%s)", code)
    _hard_exit(int(code))


if __name__ == "__main__":
    raise SystemExit(main())
