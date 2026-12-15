"""İlk kurulum sihirbazı: yerel modelleri (Whisper, isteğe bağlı Qwen3) internetten indirir.

Setup paketinde model yoktur; bu pencere ilk açılışta model klasörü boşsa gösterilir.
İndirme kaldığı yerden devam eder; iptal edilirse uygulama kapanır.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core import model_manager as mm
from core.cleaner import local_cleaner_available
from core.paths import models_dir


class _DownloadSignals(QObject):
    progress = Signal(object)
    done = Signal(bool, str)


class ModelSetupDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Dikte — İlk Kurulum")
        self.setModal(True)
        self.setMinimumWidth(640)
        self._cancel = threading.Event()
        self._running = False
        self.api_only = False
        self._cleaner_supported = local_cleaner_available()
        self._signals = _DownloadSignals(self)
        self._signals.progress.connect(self._on_progress)
        self._signals.done.connect(self._on_done)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 22)
        root.setSpacing(12)

        brand = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        h = QLabel("Dikte'ye hoş geldiniz")
        h.setStyleSheet("font-size: 22px; font-weight: 700; color: #F5F8FF;")
        s = QLabel("Oztech Software • Yerel dikte için ilk kurulum")
        s.setStyleSheet("font-size: 12px; color: #8E9CBB;")
        title_col.addWidget(h)
        title_col.addWidget(s)
        brand.addLayout(title_col, 1)
        root.addLayout(brand)

        info = QFrame()
        info.setStyleSheet("QFrame { background: #0D1527; border: 1px solid #1E2B47; border-radius: 14px; }")
        il = QVBoxLayout(info)
        il.setContentsMargins(16, 12, 16, 12)
        il.setSpacing(8)
        lbl = QLabel(
            "Yerel dikte için Whisper large-v3-turbo modeli (~1,6 GB) bu bilgisayara indirilecek. "
            "Modeller yalnızca ilk indirmede internet gerektirir; sonrasında dikte çevrimdışı çalışır.\n"
            "İndirme yarıda kalırsa kaldığı yerden devam eder."
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #C6D1E8; font-size: 13px; border: none; background: transparent;")
        il.addWidget(lbl)
        self.cleaner_check = QCheckBox(
            "Yerel temizleme modelini de indir (Qwen3 4B, ~8 GB) — 16 GB+ RAM / Apple Silicon önerilir"
        )
        self.cleaner_check.setStyleSheet("color: #C6D1E8; font-size: 12.5px;")
        il.addWidget(self.cleaner_check)
        if not self._cleaner_supported:
            # Intel macOS derlemesinde torch yok: yerel Qwen çalışmaz, indirmeyi teklif etme.
            self.cleaner_check.setVisible(False)
        if self._cleaner_supported:
            note_text = (
                "İndirilmezse dikte sonrası hızlı yazım kuralları (veya Ayarlar'da API yapılandırıldıysa API ile temizleme) uygulanır. "
                "İnternet yoksa veya modeli indirmek istemiyorsanız 'Sadece API ile başla' seçeneğini kullanabilirsiniz. "
                "macOS'ta küresel kısayol ve otomatik yapıştırma için: Sistem Ayarları → Gizlilik ve Güvenlik → Erişilebilirlik."
            )
        else:
            note_text = (
                "Bu sürümde yerel Qwen3 temizleme yoktur; dikte sonrası hızlı yazım kuralları veya (Ayarlar'da API yapılandırıldıysa) "
                "API ile temizleme kullanılır. İnternet yoksa veya yerel modeli indirmek istemiyorsanız 'Sadece API ile başla' seçeneğini kullanabilirsiniz. "
                "macOS'ta küresel kısayol ve otomatik yapıştırma için: Sistem Ayarları → Gizlilik ve Güvenlik → Erişilebilirlik."
            )
        note = QLabel(note_text)
        note.setWordWrap(True)
        note.setStyleSheet("color: #8E9CBB; font-size: 11.5px; border: none; background: transparent;")
        il.addWidget(note)
        root.addWidget(info)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.bar.setStyleSheet(
            "QProgressBar { background: #0B1222; border: 1px solid #22304E; border-radius: 5px; }"
            "QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #5578FF, stop:1 #7C5CFF); border-radius: 4px; }"
        )
        root.addWidget(self.bar)

        self.status = QLabel(f"Model klasörü: {models_dir()}")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #8E9CBB; font-size: 12px;")
        root.addWidget(self.status)

        row = QHBoxLayout()
        row.addStretch(1)
        self.exit_btn = QPushButton("Çıkış")
        self.exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.exit_btn.clicked.connect(self.reject)
        row.addWidget(self.exit_btn)
        self.api_btn = QPushButton("Sadece API ile başla")
        self.api_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.api_btn.setToolTip("Yerel model indirilmez. Dikteyi API ile kullanmak için açıldıktan sonra Ayarlar → API bölümünden sağlayıcı ve anahtar girin.")
        self.api_btn.setStyleSheet(
            "QPushButton { background: #1A2540; color: #C6D1E8; border: 1px solid #2C3D63; border-radius: 10px; padding: 10px 16px; font-weight: 600; }"
            "QPushButton:disabled { background: #141B2E; color: #63718F; }"
        )
        self.api_btn.clicked.connect(self._start_api_only)
        row.addWidget(self.api_btn)
        self.start_btn = QPushButton("Yerel modeli indir ve başla")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.setStyleSheet(
            "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #5578FF, stop:1 #7C5CFF);"
            " color: white; border: none; border-radius: 10px; padding: 10px 18px; font-weight: 700; }"
            "QPushButton:disabled { background: #232C48; color: #63718F; }"
        )
        self.start_btn.clicked.connect(self._start)
        row.addWidget(self.start_btn)
        root.addLayout(row)
        self.adjustSize()

    def _start_api_only(self) -> None:
        if self._running:
            return
        self.api_only = True
        self.accept()

    def _start(self) -> None:
        if self._running:
            return
        self._running = True
        self._cancel.clear()
        self.start_btn.setEnabled(False)
        self.api_btn.setEnabled(False)
        self.exit_btn.setText("İptal")
        self.cleaner_check.setEnabled(False)
        keys = ["whisper"] + (["cleaner"] if self.cleaner_check.isChecked() else [])
        self.status.setText("İndirme hazırlanıyor…")

        def work() -> None:
            try:
                for key in keys:
                    pack = mm.get_pack(key)
                    self._download_pack(pack)
                self._signals.done.emit(True, "")
            except mm.ModelDownloadError as exc:
                self._signals.done.emit(False, exc.message)
            except Exception as exc:
                self._signals.done.emit(False, f"Beklenmeyen hata: {exc}")

        threading.Thread(target=work, name="model-download", daemon=True).start()

    def _download_pack(self, pack: mm.ModelPack) -> None:
        mm.ensure_free_space(mm.required_bytes([pack.key]), models_dir())
        for mf in pack.files:
            if mf.optional:
                continue
            mm.download_file(
                pack, mf, root=models_dir(),
                progress=lambda d, t, n, p=pack: self._signals.progress.emit((p.label, d, t, n)),
                cancel_event=self._cancel,
            )
        if not pack.is_installed(models_dir()):
            raise mm.ModelDownloadError(f"{pack.label} indirme sonrası doğrulanamadı.", retryable=False)

    def _on_progress(self, payload: object) -> None:
        try:
            label, done, total, name = payload  # type: ignore[misc]
        except Exception:
            return
        if total and total > 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(min(1.0, done / total) * 1000))
            self.status.setText(f"{label} — {name}: {done / 1e6:.0f} / {total / 1e6:.0f} MB (%{done * 100 / total:.0f})")
        else:
            self.bar.setRange(0, 0)
            self.status.setText(f"{label} — {name}: {done / 1e6:.0f} MB indirildi")

    def _on_done(self, ok: bool, message: str) -> None:
        self._running = False
        self.bar.setRange(0, 1000)
        if ok:
            self.bar.setValue(1000)
            self.status.setText("Modeller hazır.")
            self.accept()
            return
        self.bar.setValue(0)
        self.start_btn.setEnabled(True)
        self.api_btn.setEnabled(True)
        self.exit_btn.setText("Çıkış")
        self.cleaner_check.setEnabled(True)
        if "iptal" in message.lower():
            self.status.setText("İndirme iptal edildi. Tekrar denemek için 'Yerel modeli indir ve başla' düğmesine basın.")
        else:
            self.status.setText(f"İndirilemedi: {message}")

    def reject(self) -> None:
        if self._running:
            self._cancel.set()
            self.status.setText("İptal ediliyor…")
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._running:
            self._cancel.set()
            event.ignore()
            return
        super().closeEvent(event)
