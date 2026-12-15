"""Ana pencere: yalnızca yerel dikte uygulaması.

Konuşma kaydı → Whisper (GPU) → yerel otomatik düzeltme → etkin uygulamaya yapıştırma.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from typing import Any

from PySide6.QtCore import QByteArray, QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core import corrector, paste, vad
from core.audio import AudioRecorder
from core.cleaner import CleanerEngine, CleanupError
from core.config import AppConfig, ConfigStore
from core.hotkeys import HotkeyManager
from core.paths import APP_NAME, APP_VERSION
from core.storage import HistoryStore
from core.transcriber import WhisperEngine
from core.workers import FunctionWorker
from . import icons
from .dictation_page import DictationPage
from .overlay import OverlayWindow
from .settings_page import SettingsPage

log = logging.getLogger("dikte.window")

PAGE_KEYS = ["dictation", "settings"]


def _truncate(text: str, limit: int = 90) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


class MainWindow(QMainWindow):
    def __init__(
        self,
        cfg: AppConfig,
        config_store: ConfigStore,
        history: HistoryStore,
        engine: WhisperEngine,
        recorder: AudioRecorder,
        overlay: OverlayWindow,
        hotkeys: HotkeyManager,
        cleaner: CleanerEngine | None = None,
        *,
        start_minimized: bool = False,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.store = config_store
        self.history = history
        self.engine = engine
        self.recorder = recorder
        self.overlay = overlay
        self.hotkeys = hotkeys
        self.cleaner = cleaner
        self.start_minimized = start_minimized

        self.state = "idle"               # idle | recording | transcribing | correcting
        self._process_worker: FunctionWorker | None = None
        self._suppress_cancelled = False
        self._no_speech_pending = False
        self._really_quit = False
        self._current_page = 0
        self._hotkey_problem: str | None = None

        self.setWindowTitle("Dikte — Sesli Dikte")
        self.setWindowIcon(icons.logo_icon())
        self.setMinimumSize(1080, 720)
        self.resize(1220, 820)
        if cfg.window_geometry:
            try:
                self.restoreGeometry(QByteArray.fromBase64(cfg.window_geometry.encode("ascii")))
            except Exception:
                pass

        self._build_ui()
        self._build_tray()
        self._connect_signals()
        self._load_initial_state()
        self._register_hotkey(initial=True)
        self._apply_initial_visibility()


    # ================================================================== arayüz inşası
    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- kenar çubuğu
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(238)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(16, 22, 16, 18)
        sb.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(36))
        logo.setFixedSize(46, 46)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet("background: #F5F8FF; border-radius: 12px;")
        brand.addWidget(logo)
        bcol = QVBoxLayout()
        bcol.setSpacing(0)
        brand_lbl = QLabel("Dikte")
        brand_lbl.setProperty("role", "brand")
        bcol.addWidget(brand_lbl)
        bcol.addWidget(self._tiny_label("Sesli dikte", "#7F90B5", 11))
        brand.addLayout(bcol, 1)
        sb.addLayout(brand)
        sb.addSpacing(24)

        self.nav_buttons: list[tuple[QPushButton, str]] = []
        for idx, (text, icon_name) in enumerate([("Dikte", "mic"), ("Ayarlar", "settings")]):
            btn = QPushButton("   " + text)
            btn.setProperty("nav", "true")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(46)
            btn.setIconSize(QSize(19, 19))
            btn.setIcon(icons.icon(icon_name, "#8E9CBB", 19))
            btn.clicked.connect(lambda _=False, i=idx: self.set_page(i))
            self.nav_buttons.append((btn, icon_name))
            sb.addWidget(btn)
        sb.addStretch(1)

        status_card = QFrame()
        status_card.setObjectName("sideStatus")
        sc = QVBoxLayout(status_card)
        sc.setContentsMargins(13, 12, 13, 12)
        sc.setSpacing(8)
        eng_row, self.engine_dot, self.engine_status_text = self._status_row("Konuşma modeli")
        sc.addLayout(eng_row)
        clr_row, self.cleaner_dot, self.cleaner_status_text = self._status_row("Temizleyici")
        sc.addLayout(clr_row)
        note = self._tiny_label("Tamamen yerel • internet gerekmez", "#657493", 10.5, align=Qt.AlignmentFlag.AlignHCenter)
        sc.addWidget(note)
        sb.addWidget(status_card)
        sb.addSpacing(8)
        hint = self._tiny_label("Kısayol tüm uygulamalarda çalışır", "#657493", 10.5, align=Qt.AlignmentFlag.AlignHCenter)
        sb.addWidget(hint)
        version = self._tiny_label(f"v{APP_VERSION}  •  Ses kaydı cihazdan çıkmaz", "#566584", 10, align=Qt.AlignmentFlag.AlignHCenter)
        sb.addWidget(version)

        root.addWidget(sidebar)

        # ---------------- sayfalar
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.dictation_page = DictationPage(self.cfg)
        self.settings_page = SettingsPage(self.cfg)
        self.stack.addWidget(self.dictation_page)
        self.stack.addWidget(self.settings_page)
        root.addWidget(self.stack, 1)

    @staticmethod
    def _tiny_label(text: str, color: str, size: float = 11, align=None) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {color}; font-size: {size}px; background: transparent;")
        if align is not None:
            lbl.setAlignment(align)
        return lbl

    def _status_row(self, title: str) -> tuple[QHBoxLayout, QLabel, QLabel]:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(9)
        dot = QLabel()
        dot.setFixedSize(9, 9)
        dot.setStyleSheet("background: #FBBF24; border-radius: 4px;")
        row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.setContentsMargins(0, 0, 0, 0)
        t = QLabel(title)
        t.setStyleSheet("color: #7F90B5; font-size: 10.5px; font-weight: 600; background: transparent;")
        v = QLabel("…")
        v.setStyleSheet("color: #E8EDF7; font-size: 12px; font-weight: 600; background: transparent;")
        col.addWidget(t)
        col.addWidget(v)
        row.addLayout(col, 1)
        return row, dot, v

    def _build_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("Sistem tepsisi kullanılamıyor")
            return
        tray = QSystemTrayIcon(icons.logo_icon(), self)
        tray.setToolTip("Dikte — Konuş, yazıya döksün")
        menu = QMenu()
        self.tray_dict_action = QAction(icons.icon("mic", "#C6D1E8", 18), "Dikteyi Başlat", menu)
        self.tray_dict_action.triggered.connect(self.toggle_dictation)
        menu.addAction(self.tray_dict_action)
        open_act = QAction(icons.icon("waveform", "#C6D1E8", 18), "Dikte penceresini aç", menu)
        open_act.triggered.connect(lambda: self._show_window(None))
        menu.addAction(open_act)
        set_act = QAction(icons.icon("settings", "#C6D1E8", 18), "Ayarlar", menu)
        set_act.triggered.connect(lambda: self._show_window(1))
        menu.addAction(set_act)
        menu.addSeparator()
        quit_act = QAction(icons.icon("power", "#E6A0AF", 18), "Çıkış", menu)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(quit_act)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self.tray = tray
        self._tray_menu = menu

    # ================================================================== sinyaller
    def _connect_signals(self) -> None:
        self.overlay.stop_requested.connect(lambda: self._stop_recording(finalize=True))
        self.overlay.cancel_requested.connect(self._cancel_recording)

        self.recorder.level.connect(self._on_level)
        self.recorder.auto_stop_requested.connect(lambda: self._stop_recording(finalize=True))
        self.recorder.no_speech_detected.connect(self._on_no_speech)
        self.recorder.finished.connect(self._on_audio_finished)
        self.recorder.cancelled.connect(self._on_recorder_cancelled)
        self.recorder.error.connect(self._on_recorder_error)

        self.hotkeys.activated.connect(self._on_hotkey)
        self.engine.ready.connect(self._on_engine_ready)
        self.engine.failed.connect(self._on_engine_failed)
        self.engine.loading_progress.connect(self._on_engine_progress)
        if self.cleaner is not None:
            self.cleaner.ready.connect(self._on_cleaner_ready)
            self.cleaner.failed.connect(self._on_cleaner_failed)
            self.cleaner.loading_progress.connect(self._on_cleaner_progress)

        self.dictation_page.mic_clicked.connect(self._on_mic_clicked)
        self.dictation_page.delete_requested.connect(self._on_delete_history)
        self.dictation_page.clear_requested.connect(self._on_clear_history)

        self.settings_page.save_requested.connect(self._on_settings_saved)
        self.settings_page.quit_requested.connect(self._quit_app)

    def _load_initial_state(self) -> None:
        self.history.load()
        self.dictation_page.set_history(self.history.items)
        if self.history.items:
            latest = self.history.items[0]
            raw = str(latest.get("raw", ""))
            text = str(latest.get("text", ""))
            corrected = bool(latest.get("corrected", raw != text))
            method = str(latest.get("method", "rules" if corrected else "off"))
            self.dictation_page.set_latest(text, raw, corrected, method)
        self._update_engine_status()
        self._update_cleaner_status()
        self.dictation_page.set_engine_state("loading", "Konuşma modeli yükleniyor…")
        self._update_tray_texts()
        self.set_page(1 if self.cfg.window_page == "settings" else 0)

    def _apply_initial_visibility(self) -> None:
        if self.start_minimized and self.tray is not None:
            self.hide()
        else:
            self.show()
        if self._hotkey_problem:
            QTimer.singleShot(800, self._warn_hotkey_problem)

    # ================================================================== yardımcılar
    def set_page(self, idx: int) -> None:
        idx = max(0, min(1, int(idx)))
        self._current_page = idx
        self.stack.setCurrentIndex(idx)
        for i, (btn, icon_name) in enumerate(self.nav_buttons):
            btn.blockSignals(True)
            btn.setChecked(i == idx)
            btn.blockSignals(False)
            btn.setIcon(icons.icon(icon_name, "#FFFFFF" if i == idx else "#8E9CBB", 19))
            btn.setIconSize(QSize(19, 19))
        self.cfg.window_page = PAGE_KEYS[idx]

    def _show_window(self, page: int | None = None) -> None:
        if page is not None:
            self.set_page(page)
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
            except Exception:
                pass

    def _toast(self, title: str, subtitle: str = "", kind: str = "info", duration_ms: int = 1800) -> None:
        """Dikte akışını bozmadan ekranın altında kısa bildirim gösterir."""
        if self.state == "recording":
            return
        self.overlay.show_toast(title, subtitle, kind, duration_ms)

    def _beep(self, start: bool) -> None:
        if not self.cfg.beep:
            return

        def run() -> None:
            try:
                import winsound

                if start:
                    winsound.Beep(880, 50)
                    winsound.Beep(1175, 55)
                else:
                    winsound.Beep(700, 65)
            except Exception:
                pass

        threading.Thread(target=run, daemon=True).start()

    def _set_dot(self, dot: QLabel, color: str) -> None:
        dot.setStyleSheet(f"background: {color}; border-radius: 4px;")

    def _update_engine_status(self) -> None:
        status = self.engine.status()
        state = status.get("state")
        if state == "ready":
            dev = str(status.get("device", ""))
            kind = "GPU" if "GPU" in dev else ("CPU" if "CPU" in dev else "Hazır")
            self._set_dot(self.engine_dot, "#34D399")
            self.engine_status_text.setText("Hazır • GPU" if kind == "GPU" else ("Hazır • CPU" if kind == "CPU" else "Hazır"))
            self.engine_status_text.setToolTip(dev)
            self.engine_dot.setToolTip(dev)
        elif state == "error":
            tip = status.get("error") or "Konuşma modeli yüklenemedi"
            self._set_dot(self.engine_dot, "#FF6B81")
            self.engine_status_text.setText("Yüklenemedi")
            self.engine_status_text.setToolTip(tip)
            self.engine_dot.setToolTip(tip)
        else:
            self._set_dot(self.engine_dot, "#FBBF24")
            self.engine_status_text.setText("Yükleniyor…")
            tip = "Konuşma modeli belleğe yükleniyor…"
            self.engine_status_text.setToolTip(tip)
            self.engine_dot.setToolTip(tip)

    def _update_cleaner_status(self) -> None:
        if self.cleaner is None or not self.cfg.cleanup_enabled:
            self._set_dot(self.cleaner_dot, "#4B5A78")
            self.cleaner_status_text.setText("Kapalı")
            tip = "Yerel yapay zekâ ile temizleme kapalı. Yalnızca hızlı yazım kuralları kullanılıyor."
            self.cleaner_status_text.setToolTip(tip)
            self.cleaner_dot.setToolTip(tip)
            return
        status = self.cleaner.status()
        state = status.get("state")
        if state == "ready":
            dev = str(status.get("device", ""))
            self._set_dot(self.cleaner_dot, "#34D399")
            self.cleaner_status_text.setText("Hazır • GPU" if "GPU" in dev else ("Hazır • CPU" if "CPU" in dev else "Hazır"))
            tip = f"Yerel temizleme modeli: Qwen3 4B Instruct\n{dev}\nYükleme: {status.get('load_seconds')} sn"
            self.cleaner_status_text.setToolTip(tip)
            self.cleaner_dot.setToolTip(tip)
        elif state == "error":
            self._set_dot(self.cleaner_dot, "#FBBF24")
            self.cleaner_status_text.setText("Kullanılamıyor")
            tip = (status.get("error") or "Temizleme modeli yüklenemedi") + "\nDikte, hızlı kurallarla çalışmaya devam eder."
            self.cleaner_status_text.setToolTip(tip)
            self.cleaner_dot.setToolTip(tip)
        elif state == "loading":
            self._set_dot(self.cleaner_dot, "#FBBF24")
            self.cleaner_status_text.setText("Yükleniyor…")
            tip = "Yerel temizleme modeli belleğe yükleniyor…"
            self.cleaner_status_text.setToolTip(tip)
            self.cleaner_dot.setToolTip(tip)
        else:
            self._set_dot(self.cleaner_dot, "#FBBF24")
            self.cleaner_status_text.setText("Sırada…")
            tip = "Temizleme modeli, konuşma modeli hazır olunca yüklenecek."
            self.cleaner_status_text.setToolTip(tip)
            self.cleaner_dot.setToolTip(tip)

    def _on_cleaner_progress(self, message: str) -> None:
        self._update_cleaner_status()

    def _on_cleaner_ready(self, info: dict[str, Any]) -> None:
        self._update_cleaner_status()
        log.info("Temizleme motoru hazır: %s", info.get("device"))

    def _on_cleaner_failed(self, message: str) -> None:
        self._update_cleaner_status()
        log.warning("Temizleme modeli kullanılamıyor, hızlı kurallara düşülecek: %s", message)

    def _update_tray_texts(self) -> None:
        try:
            if self.state == "recording":
                self.tray_dict_action.setText("Dikteyi Durdur")
            else:
                self.tray_dict_action.setText(f"Dikteyi Başlat ({self.cfg.hotkey_dictation})")
        except Exception:
            pass

    # ================================================================== kısayol
    def _register_hotkey(self, initial: bool = False) -> None:
        self._hotkey_problem = None
        try:
            self.hotkeys.unregister_all()
        except Exception:
            pass
        if not self.hotkeys.register("dictation", self.cfg.hotkey_dictation):
            self._hotkey_problem = self.cfg.hotkey_dictation
        if self._hotkey_problem and not initial:
            self._warn_hotkey_problem()

    def _warn_hotkey_problem(self) -> None:
        if not self._hotkey_problem:
            return
        title = "Kısayol kaydedilemedi"
        sub = (
            f"{self._hotkey_problem} başka bir uygulamayla çakışıyor olabilir. "
            "Ayarlar'dan farklı bir kombinasyon seçin; dilerseniz ekrandaki mikrofon düğmesini de kullanabilirsiniz."
        )
        if self.isVisible():
            self.overlay.show_toast(title, sub, "info", 3600)
        elif self.tray is not None:
            self.tray.showMessage(title, sub, QSystemTrayIcon.MessageIcon.Warning, 5000)

    def _on_hotkey(self, name: str) -> None:
        log.info("Kısayol tetiklendi: %s", name)
        if name == "dictation":
            self.toggle_dictation()

    # ================================================================== kayıt akışı
    def _on_mic_clicked(self) -> None:
        if self.state == "recording":
            self._stop_recording(finalize=True)
        elif self.state == "idle":
            self._start_capture()
        else:
            self._toast("İşlem sürüyor", "Mevcut diktenin tamamlanmasını bekleyin.", "info", 1400)

    def toggle_dictation(self) -> None:
        if self.state == "recording":
            self._stop_recording(finalize=True)
        elif self.state == "idle":
            self._start_capture()
        else:
            self._toast("İşlem sürüyor", "Mevcut diktenin tamamlanmasını bekleyin.", "info", 1400)

    def _start_capture(self) -> None:
        if self.state != "idle":
            return
        if not self.engine.is_ready:
            if self.engine.state == "error":
                self._toast("Konuşma modeli yüklenemedi", (self.engine.error or "Ayrıntı için günlük dosyasına bakın."), "error", 2800)
            else:
                self._toast("Model hazırlanıyor…", "Konuşma modeli yükleniyor; birkaç saniye içinde tekrar deneyin.", "info", 1800)
            return
        self.state = "recording"
        self._no_speech_pending = False
        self._beep(start=True)
        self.dictation_page.set_recording_phase("recording")
        self.dictation_page.set_level(0.0)
        self.overlay.show_recording(self.cfg.hotkey_dictation)
        self._update_tray_texts()
        ok = self.recorder.start(
            self.cfg.mic_device,
            auto_stop=bool(self.cfg.auto_stop),
            silence_seconds=float(self.cfg.silence_seconds),
        )
        if not ok and self.state == "recording":
            self._reset_to_idle_ui()
            self.overlay.show_toast("Mikrofon başlatılamadı", "Ayarlar'dan mikrofon seçiminizi kontrol edin.", "error", 2600)

    def _stop_recording(self, *, finalize: bool) -> None:
        if self.state != "recording" or not self.recorder.is_recording:
            return
        self._beep(start=False)
        # recorder.stop() finished/cancelled sinyalini senkron yayınlar; durum orada güncellenir
        self.recorder.stop()

    def _cancel_recording(self) -> None:
        if self.state == "recording" and self.recorder.is_recording:
            self.recorder.cancel()
        elif self.state == "recording":
            self._reset_to_idle_ui()
            self.overlay.hide_now()

    def _on_level(self, level: float) -> None:
        if self.state == "recording":
            self.overlay.set_level(level)
            self.dictation_page.set_level(level)

    def _on_no_speech(self) -> None:
        if self.state != "recording":
            return
        self._no_speech_pending = True
        if self.recorder.is_recording:
            self.recorder.cancel()
        else:
            self._reset_to_idle_ui()
            self.overlay.show_toast("Ses algılanamadı", "Mikrofonun açık ve size dönük olduğundan emin olun.", "info", 2400)

    def _on_recorder_cancelled(self) -> None:
        if self._suppress_cancelled:
            return
        was_no_speech = self._no_speech_pending
        self._no_speech_pending = False
        if self.state == "recording":
            self._reset_to_idle_ui()
            if was_no_speech:
                self.overlay.show_toast("Ses algılanamadı", "Mikrofonun açık ve size dönük olduğundan emin olun.", "info", 2400)
            else:
                self.overlay.show_toast("Kayıt iptal edildi", "", "info", 900)

    def _on_recorder_error(self, message: str) -> None:
        log.warning("Kayıt hatası: %s", message)
        if self.state != "recording":
            return
        self._suppress_cancelled = True
        try:
            if self.recorder.is_recording:
                self.recorder.cancel()
        except Exception:
            pass
        self._suppress_cancelled = False
        self._reset_to_idle_ui()
        self.overlay.show_toast("Mikrofon hatası", _truncate(message, 150), "error", 3000)

    def _reset_to_idle_ui(self) -> None:
        self.state = "idle"
        self._process_worker = None
        self.dictation_page.set_recording_phase("idle")
        if self.engine.is_ready:
            self.dictation_page.set_engine_state("ready", self.engine.device)
        elif self.engine.state == "error":
            self.dictation_page.set_engine_state("error", self.engine.error or "")
        self._update_tray_texts()

    def _on_audio_finished(self, audio, sample_rate: int) -> None:
        if self.state != "recording":
            return
        cfg_snapshot = self.cfg.copy()
        self.state = "transcribing"
        self.overlay.show_processing("Yazıya dökülüyor…", "Yerel Whisper modeli çalışıyor")
        self.dictation_page.set_recording_phase("transcribing")
        self._update_tray_texts()

        worker = FunctionWorker(self._transcribe_job, audio, sample_rate, cfg_snapshot, with_progress=True)
        worker.signals.progress.connect(lambda stage, w=worker: self._on_transcribe_progress(stage, w))
        worker.signals.finished.connect(lambda result, w=worker: self._on_transcript_ready(result, w))
        worker.signals.error.connect(lambda msg, w=worker: self._on_transcribe_error(msg, w))
        self._process_worker = worker
        QThreadPool.globalInstance().start(worker)

    def _transcribe_job(self, audio, sample_rate: int, cfg: AppConfig, progress=None) -> dict[str, Any]:
        # 1) Kayıtta gerçekten konuşma var mı? (kaydın kendi gürültü tabanına göre göreli karar)
        has_voice, stats = vad.has_speech(audio, sample_rate)
        duration = float(len(audio)) / float(sample_rate or 1)
        log.info(
            "VAD: gurultu=%.1f dB, tepe=%.1f dB, sesli=%.2f sn, sure=%.2f sn -> %s",
            stats.get("noise_db", -120.0), stats.get("speech_db", -120.0),
            stats.get("voiced_seconds", 0.0), duration, "konusma var" if has_voice else "sessiz",
        )
        if not has_voice:
            return {"raw": "", "text": "", "corrected": False, "reason": "silent"}
        # 2) Yazıya dökme (motor 16 kHz'e kendisi yeniden örnekler)
        raw = self.engine.transcribe(audio, sample_rate, language=cfg.language, vocab=cfg.vocab_list())
        raw = " ".join((raw or "").split())
        if raw and vad.looks_like_hallucination(raw, duration):
            log.info("Whisper sessizlik uydurması elendi: %r", raw)
            raw = ""
        if not raw:
            return {"raw": "", "text": "", "corrected": False, "reason": "empty"}

        # 3) Hızlı kural motoru (her zaman yerel, milisaniyeler)
        vocab = cfg.vocab_list()
        rule_text = raw
        if cfg.auto_correct:
            rule_text, _ = corrector.apply_rules(raw, vocab)
            rule_text = " ".join((rule_text or "").split()) or raw

        # 4) Yerel yapay zekâ ile temizleme (dolgu sözcükleri, noktalama, özel adlar)
        if not cfg.cleanup_enabled:
            changed = rule_text != raw
            return {"raw": raw, "text": rule_text, "corrected": changed, "method": "rules" if changed else "off"}
        if progress is not None:
            progress("cleaning")
        try:
            if self.cleaner is None:
                raise CleanupError("Temizleme motoru kullanılamıyor.")
            cleaned = self.cleaner.clean(rule_text, vocab)
            cleaned = cleaned.strip() if "\n" in cleaned else " ".join((cleaned or "").split())
            if not cleaned:
                raise CleanupError("Temizleme boş sonuç döndürdü.")
            return {"raw": raw, "text": cleaned, "corrected": cleaned != raw, "method": "llm"}
        except Exception as exc:
            log.info("Temizleme yapılamadı, hızlı kural sonucu kullanılacak: %s", exc)
            changed = rule_text != raw
            return {"raw": raw, "text": rule_text, "corrected": changed, "method": "fallback"}

    def _on_transcribe_progress(self, stage: str, worker: FunctionWorker) -> None:
        if worker is not self._process_worker or self.state != "transcribing":
            return
        if stage in ("cleaning", "correcting"):
            self.state = "correcting"
            self.overlay.show_processing("Temizleniyor…", "Dolgu sözcükleri, noktalama ve yazım düzenleniyor")
            self.dictation_page.set_recording_phase("correcting")

    def _on_transcript_ready(self, result: Any, worker: FunctionWorker) -> None:
        if worker is not self._process_worker:
            return
        if not isinstance(result, dict):
            self._on_transcribe_error("Beklenmeyen işlem sonucu", worker)
            return
        raw = str(result.get("raw", ""))
        text = str(result.get("text", ""))
        corrected = bool(result.get("corrected", False))
        method = str(result.get("method", "rules" if corrected else "off"))
        if not text.strip():
            self._reset_to_idle_ui()
            self.overlay.show_toast(
                "Ses algılanamadı",
                "Mikrofonun açık ve size dönük olduğundan emin olun; biraz daha yüksek sesle tekrar deneyin.",
                "info", 2600,
            )
            return
        self.history.add(raw, text, corrected=corrected, method=method)
        self.dictation_page.set_history(self.history.items)
        self.dictation_page.set_latest(text, raw, corrected, method)
        self._reset_to_idle_ui()

        outcome = self._deliver_dictation_text(text)
        preview = _truncate(text, 90)
        if method == "fallback" and self.cfg.cleanup_enabled:
            preview = "Temizleme atlandı; hızlı kurallar uygulandı. " + _truncate(text, 68)
        if outcome == "pasted":
            self.overlay.show_toast("Yapıştırıldı ✓", preview, "success", 1200)
        elif outcome == "inserted":
            self.overlay.show_toast("Yazıldı ✓", preview, "success", 1000)
        else:
            self.overlay.show_toast("Panoya kopyalandı ✓", "Son dikte kutusundan veya Ctrl+V ile kullanabilirsiniz.", "success", 1600)

    def _on_transcribe_error(self, message: str, worker: FunctionWorker) -> None:
        if worker is not self._process_worker:
            return
        log.warning("Dikte işlenemedi: %s", message)
        self._reset_to_idle_ui()
        self.overlay.show_toast("Dikte yapılamadı", _truncate(message, 150), "error", 3200)

    def _deliver_dictation_text(self, text: str) -> str:
        """Metni etkin uygulamaya yapıştırır; kendi penceremizdeyse odaktaki metin alanına ekler."""
        if not self.cfg.auto_paste:
            QGuiApplication.clipboard().setText(text)
            return "copied"
        if paste.foreground_is_current_process():
            w = QApplication.focusWidget()
            if w is self.dictation_page.latest_edit:
                # Son dikte kutusu zaten az önce güncellendi; oraya tekrar eklemeyi önle
                QGuiApplication.clipboard().setText(text)
                return "copied"
            if isinstance(w, QPlainTextEdit):
                w.insertPlainText(text)
                return "inserted"
            if isinstance(w, QLineEdit):
                w.insert(text)
                return "inserted"
            if isinstance(w, QTextEdit):
                w.insertPlainText(text)
                return "inserted"
            QGuiApplication.clipboard().setText(text)
            return "copied"
        QGuiApplication.clipboard().setText(text)
        QApplication.processEvents()
        try:
            paste.release_modifiers()
        except Exception:
            pass
        time.sleep(0.05)
        paste.send_ctrl_v()
        return "pasted"

    # ================================================================== motor sinyalleri
    def _on_engine_progress(self, message: str) -> None:
        self._update_engine_status()
        if self.engine.state != "ready":
            self.dictation_page.set_engine_state("loading", message)

    def _on_engine_ready(self, info: dict[str, Any]) -> None:
        self._update_engine_status()
        self.dictation_page.set_engine_state("ready", str(info.get("device", "")))
        log.info("Konuşma motoru hazır: %s", info.get("device"))
        # Konuşma modeli hazır olunca yerel temizleme modelini arka planda yükle
        if self.cleaner is not None and self.cfg.cleanup_enabled and self.cleaner.state in ("idle", "error"):
            self.cleaner.start_loading()
        self._update_cleaner_status()

    def _on_engine_failed(self, message: str) -> None:
        self._update_engine_status()
        self.dictation_page.set_engine_state("error", message)
        log.error("Konuşma motoru yüklenemedi: %s", message)
        self._toast("Konuşma modeli yüklenemedi", _truncate(message, 150), "error", 3600)

    # ================================================================== geçmiş / ayarlar
    def _on_delete_history(self, entry_id: str) -> None:
        self.history.delete(entry_id)
        self.dictation_page.set_history(self.history.items)

    def _on_clear_history(self) -> None:
        if not self.history.items:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Dikte geçmişini temizle")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("Tüm dikte geçmişi silinsin mi?")
        box.setInformativeText("Bu işlem geri alınamaz. Son dikte kutusundaki metin silinmez.")
        yes = box.addButton("Temizle", QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton("Vazgeç", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() is yes:
            self.history.clear()
            self.dictation_page.set_history([])

    def _on_settings_saved(self, draft: AppConfig) -> None:
        try:
            self.store.save(draft)
        except Exception as exc:
            log.exception("Ayarlar kaydedilemedi")
            self.settings_page.mark_save_failed(str(exc))
            return
        old = self.cfg
        self.cfg = draft
        try:
            if old.start_with_windows != draft.start_with_windows:
                paste.set_autostart(bool(draft.start_with_windows))
        except Exception as exc:
            log.warning("Otomatik başlatma güncellenemedi: %s", exc)
        if self.cleaner is not None and draft.cleanup_enabled and self.cleaner.state in ("idle", "error"):
            self.cleaner.start_loading()
        self._update_cleaner_status()
        self.dictation_page.refresh_config(draft)
        self.settings_page.mark_saved(draft)
        self._update_tray_texts()
        self._register_hotkey(initial=False)

    # ================================================================== tepsi / kapatma
    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_window(None)

    def _save_window_state(self) -> None:
        try:
            if self.isVisible() and not self.isMinimized():
                self.cfg.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self.cfg.window_page = PAGE_KEYS[self._current_page]
            self.store.save(self.cfg)
        except Exception as exc:
            log.warning("Pencere durumu kaydedilemedi: %s", exc)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._really_quit:
            self._save_window_state()
            event.accept()
            return
        if self.cfg.minimize_to_tray and self.tray is not None:
            self._save_window_state()
            self.hide()
            event.ignore()
            if not self.cfg.tray_hint_shown:
                self.cfg.tray_hint_shown = True
                try:
                    self.store.save(self.cfg)
                except Exception:
                    pass
                self.tray.showMessage(
                    "Dikte arka planda çalışıyor",
                    f"Dikteyi her yerde {self.cfg.hotkey_dictation} ile kullanabilirsiniz. Tamamen çıkmak için sistem tepsisindeki Dikte simgesine sağ tıklayın.",
                    QSystemTrayIcon.MessageIcon.Information,
                    5000,
                )
            return
        self._quit_app()
        event.ignore()

    def shutdown(self) -> None:
        """Uygulamadan çıkarken kaynakları serbest bırakır (idempotent)."""
        try:
            if self.recorder.is_recording:
                self.recorder.cancel()
        except Exception:
            pass
        try:
            self.hotkeys.detach()
        except Exception:
            pass
        try:
            if self.overlay.isVisible():
                self.overlay.hide_now()
        except Exception:
            pass
        try:
            if self.tray is not None:
                self.tray.hide()
        except Exception:
            pass

    def _quit_app(self) -> None:
        if self._really_quit:
            return
        self._really_quit = True
        self._save_window_state()
        self.shutdown()
        QApplication.quit()
