"""Dikte sayfası: büyük mikrofon düğmesi, son dikte ve geçmiş."""
from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme
from .widgets import (
    HotkeyChip,
    MicOrb,
    make_button,
    make_card,
    make_icon_button,
    make_label,
    recolor_button,
)


def format_timestamp(ts: float) -> str:
    try:
        lt = time.localtime(ts)
        now = time.localtime()
        if (lt.tm_year, lt.tm_yday) == (now.tm_year, now.tm_yday):
            return time.strftime("Bugün %H:%M", lt)
        yesterday = time.localtime(ts - 86400)
        if (lt.tm_year, lt.tm_yday) == (yesterday.tm_year, yesterday.tm_yday):
            return time.strftime("Dün %H:%M", lt)
        return time.strftime("%d.%m.%Y %H:%M", lt)
    except Exception:
        return ""


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def _correction_labels(method: str) -> tuple[str, str, str]:
    """Düzeltme yöntemine göre rozet metni, rolü ve ipucu."""
    if method == "llm":
        return (
            "Temizlendi",
            "badge",
            "Yerel yapay zekâ ile temizlendi: dolgu sözcükleri çıkarıldı; noktalama, yazım ve özel adlar düzeltildi.",
        )
    if method == "api_llm":
        return (
            "API ile temizlendi",
            "badge-ai",
            "Metin, seçilen API sağlayıcısının sohbet modeliyle temizlendi: dolgu sözcükleri çıkarıldı; noktalama ve yazım düzeltildi.",
        )
    if method == "fallback":
        return (
            "Kurallarla düzeltildi",
            "badge-warn",
            "Temizleme bu sırada tamamlanamadı; hızlı yazım kuralları uygulandı. Metin kaybolmadı.",
        )
    return ("Düzeltildi", "badge", "Hızlı yazım ve noktalama kuralları uygulandı.")


class DictationPage(QWidget):
    mic_clicked = Signal()
    copy_requested = Signal(str)
    delete_requested = Signal(str)
    clear_requested = Signal()

    def __init__(self, cfg, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._engine_state = "idle"
        self._engine_detail = ""
        self._phase = "idle"
        self._phase_detail = ""
        self._history: list[dict[str, Any]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll)

        holder = QWidget()
        holder.setObjectName("transparent")
        holder_l = QHBoxLayout(holder)
        holder_l.setContentsMargins(34, 28, 34, 36)
        holder_l.addStretch(1)
        content = QWidget()
        content.setObjectName("transparent")
        content.setMaximumWidth(1060)
        content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        holder_l.addWidget(content, 40)
        holder_l.addStretch(1)
        scroll.setWidget(holder)

        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(20)

        # ---------------- başlık
        header = QVBoxLayout()
        header.setSpacing(5)
        header.addWidget(make_label("Dikte", "h1"))
        header.addWidget(make_label("Konuşun; yazıya döksün, istediğiniz her uygulamaya otomatik yapıştırsın.", "subtitle"))
        lay.addLayout(header)

        # ---------------- kahraman kart
        hero = QFrame()
        hero.setProperty("hero", "true")
        hero_l = QHBoxLayout(hero)
        hero_l.setContentsMargins(26, 22, 28, 24)
        hero_l.setSpacing(26)

        left = QVBoxLayout()
        left.setSpacing(8)
        left.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.orb = MicOrb()
        self.orb.clicked.connect(self.mic_clicked.emit)
        left.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignHCenter)
        self.status_label = make_label("Konuşmaya hazır", "h2", align=Qt.AlignmentFlag.AlignHCenter)
        left.addWidget(self.status_label)
        self.hint_label = make_label("Mikrofona tıklayın veya kısayolu kullanın", "muted", wrap=True, align=Qt.AlignmentFlag.AlignHCenter)
        self.hint_label.setMaximumWidth(228)
        left.addWidget(self.hint_label)
        left.addStretch(1)
        hero_l.addLayout(left, 0)

        right = QVBoxLayout()
        right.setSpacing(10)
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        top_row.addWidget(make_label("SON DİKTE", "section"))
        self.badge = QLabel("")
        self.badge.setProperty("role", "badge")
        self.badge.setVisible(False)
        top_row.addWidget(self.badge)
        top_row.addStretch(1)
        self.copy_btn = make_button("Kopyala", variant="ghost", icon_name="copy", icon_color="#9DAAC9", tooltip="Son dikteyi panoya kopyala")
        self.copy_btn.clicked.connect(self._copy_latest)
        top_row.addWidget(self.copy_btn)
        right.addLayout(top_row)

        self.latest_edit = QPlainTextEdit()
        self.latest_edit.setObjectName("latestText")
        self.latest_edit.setPlaceholderText("Henüz bir dikte yok. Mikrofona basıp konuşmaya başlayın; söyledikleriniz burada görünecek.")
        self.latest_edit.setMinimumHeight(108)
        self.latest_edit.setMaximumHeight(128)
        self.latest_edit.setTabChangesFocus(True)
        self.latest_edit.setToolTip("Gerekirse burada düzenleyebilir, ardından kopyalayabilirsiniz.")
        latest_wrap = QFrame()
        latest_wrap.setProperty("card", "soft")
        lw = QVBoxLayout(latest_wrap)
        lw.setContentsMargins(14, 10, 14, 10)
        lw.addWidget(self.latest_edit)
        right.addWidget(latest_wrap)

        self.latest_meta = make_label("Dikte ettiğiniz metin, imlecin bulunduğu uygulamaya otomatik yapıştırılır.", "tiny", wrap=True)
        right.addWidget(self.latest_meta)

        hotkeys = QHBoxLayout()
        hotkeys.setContentsMargins(0, 2, 0, 0)
        hotkeys.setSpacing(10)
        self.hotkey_chip = HotkeyChip(["Ctrl", "Alt", "D"], "Dikteyi başlat / durdur", icon_name="mic")
        hotkeys.addWidget(self.hotkey_chip)
        hotkeys.addStretch(1)
        right.addLayout(hotkeys)
        right.addStretch(1)
        hero_l.addLayout(right, 1)
        lay.addWidget(hero)

        # ---------------- geçmiş başlığı
        hist_head = QHBoxLayout()
        hist_head.setSpacing(8)
        hist_head.addWidget(make_label("Dikte geçmişi", "h2"))
        self.count_badge = QLabel("0")
        self.count_badge.setProperty("role", "chip")
        hist_head.addWidget(self.count_badge)
        hist_head.addStretch(1)
        self.clear_btn = make_button("Tümünü temizle", variant="danger", icon_name="trash", icon_color="#C98A98")
        self.clear_btn.clicked.connect(self.clear_requested.emit)
        hist_head.addWidget(self.clear_btn)
        lay.addLayout(hist_head)

        self.history_container = QVBoxLayout()
        self.history_container.setSpacing(10)
        lay.addLayout(self.history_container)
        lay.addStretch(1)

        self.set_history([])
        self.refresh_config(cfg)
        self.set_engine_state("idle", "")

    # ------------------------------------------------------------------ yapılandırma / durum
    def refresh_config(self, cfg) -> None:
        self.cfg = cfg
        self.hotkey_chip.set_keys(str(cfg.hotkey_dictation).split("+"))
        self.hint_label.setToolTip(f"Dikte kısayolu: {cfg.hotkey_dictation}")
        self.latest_meta.setText(
            "Dikte ettiğiniz metin, imlecin bulunduğu uygulamaya otomatik yapıştırılır."
            if cfg.auto_paste
            else "Otomatik yapıştırma kapalı. Dikte sonrası metni buradan kopyalayabilirsiniz."
        )
        self._update_phase_labels()

    def set_history(self, items: list[dict[str, Any]]) -> None:
        self._history = list(items)
        while self.history_container.count():
            child = self.history_container.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()
        self.count_badge.setText(str(len(items)))
        self.clear_btn.setVisible(bool(items))
        if not items:
            empty = make_card("soft")
            el = QHBoxLayout(empty)
            el.setContentsMargins(18, 18, 18, 18)
            el.setSpacing(14)
            ico = QLabel()
            ico.setPixmap(icons.pixmap("list", "#5F7199", 26))
            ico.setFixedSize(44, 44)
            ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ico.setStyleSheet("background: #131D34; border-radius: 12px;")
            el.addWidget(ico)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(make_label("Geçmişiniz burada birikecek", "body-strong"))
            col.addWidget(make_label("İlk diktenizden sonra her kaydı buradan kopyalayabilir veya silebilirsiniz. Son 60 dikte saklanır.", "muted", wrap=True))
            el.addLayout(col, 1)
            self.history_container.addWidget(empty)
            return
        for entry in items:
            self.history_container.addWidget(self._make_history_card(entry))

    def _make_history_card(self, entry: dict[str, Any]) -> QWidget:
        card = make_card("soft")
        lay = QHBoxLayout(card)
        lay.setContentsMargins(16, 12, 10, 12)
        lay.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(4)
        meta = QHBoxLayout()
        meta.setSpacing(8)
        meta.addWidget(make_label(format_timestamp(float(entry.get("ts", time.time()))), "tiny"))
        raw = str(entry.get("raw", ""))
        text = str(entry.get("text", ""))
        corrected = bool(entry.get("corrected")) and raw != text
        method = str(entry.get("method", "rules"))
        if corrected:
            badge_text, badge_role, tip_text = _correction_labels(method)
            b = make_label(badge_text, badge_role)
            b.setToolTip(f"{tip_text}\n\nHam çıktı:\n{raw}")
            meta.addWidget(b)
        meta.addWidget(make_label(f"{len(text)} karakter", "tiny"))
        if corrected:
            tip = QLabel("Ham çıktıyı gör")
            tip.setProperty("role", "tiny")
            tip.setStyleSheet(f"color: {theme.DIM}; text-decoration: underline;")
            tip.setToolTip(f"Ham çıktı:\n{raw}")
            meta.addWidget(tip)
        meta.addStretch(1)
        col.addLayout(meta)
        text_lbl = QLabel(text)
        text_lbl.setWordWrap(True)
        text_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text_lbl.setStyleSheet(f"color: {theme.TEXT}; font-size: 13.5px; background: transparent;")
        col.addWidget(text_lbl)
        lay.addLayout(col, 1)

        copy_btn = make_icon_button("copy", "Kopyala", color="#8FA0C2")
        copy_btn.clicked.connect(lambda _=False, t=text, b=copy_btn: self._copy_with_feedback(t, b))
        lay.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignTop)
        del_btn = make_icon_button("trash", "Sil", color="#8FA0C2")
        del_btn.clicked.connect(lambda _=False, i=str(entry.get("id", "")): self.delete_requested.emit(i))
        lay.addWidget(del_btn, 0, Qt.AlignmentFlag.AlignTop)
        return card

    # ------------------------------------------------------------------ motor / kayıt durumu
    def set_engine_state(self, state: str, detail: str = "") -> None:
        self._engine_state = state
        self._engine_detail = detail
        self._update_phase_labels()

    def set_recording_phase(self, phase: str, detail: str = "") -> None:
        self._phase = phase
        self._phase_detail = detail or ""
        self._update_phase_labels()

    def set_level(self, level: float) -> None:
        if self._phase == "recording":
            self.orb.set_level(level)

    def _update_phase_labels(self) -> None:
        if self._phase == "recording":
            self.orb.setEnabled(True)
            self.orb.set_state("recording")
            self.status_label.setText("Dinliyorum…")
            self.hint_label.setText("Konuşun; sustuğunuzda otomatik duracak. Durdurmak için tıklayın.")
            return
        if self._phase in ("transcribing", "correcting"):
            self.orb.setEnabled(True)
            self.orb.set_state("processing")
            if self._phase == "correcting":
                self.status_label.setText("Temizleniyor…")
                self.hint_label.setText("Dolgu sözcükleri, noktalama ve yazım düzenleniyor.")
            else:
                self.status_label.setText("Yazıya dökülüyor…")
                self.hint_label.setText(self._phase_detail or "Yerel Whisper modeli çalışıyor.")
            return
        if self._engine_state == "ready":
            self.orb.setEnabled(True)
            self.orb.set_state("ready")
            self.status_label.setText("Konuşmaya hazır")
            self.hint_label.setText("Mikrofona tıklayın veya kısayolu kullanın")
        elif self._engine_state == "loading":
            self.orb.setEnabled(False)
            self.orb.set_state("loading")
            self.status_label.setText("Model hazırlanıyor…")
            self.hint_label.setText(self._engine_detail or "İlk açılışta birkaç saniye sürebilir.")
        elif self._engine_state == "error":
            self.orb.setEnabled(False)
            self.orb.set_state("loading")
            if self._engine_detail == "API yapılandırılmamış":
                self.status_label.setText("API yapılandırılmamış")
                self.hint_label.setText("Ayarlar → API bölümünden bir sağlayıcı ve API anahtarı girin.")
            else:
                self.status_label.setText("Model yüklenemedi")
                self.hint_label.setText(self._engine_detail or "Ayrıntı için uygulamayı yeniden başlatın veya günlük dosyasına bakın.")
        else:
            self.orb.setEnabled(False)
            self.orb.set_state("loading")
            self.status_label.setText("Hazırlanıyor…")
            self.hint_label.setText("Konuşma modeli başlatılıyor…")

    # ------------------------------------------------------------------ son dikte
    def set_latest(self, text: str, raw: str = "", corrected: bool = False, method: str = "off") -> None:
        self.latest_edit.setPlainText(text)
        if corrected and raw and raw != text:
            badge_text, badge_role, tip_text = _correction_labels(method)
            self.badge.setText(badge_text)
            self.badge.setProperty("role", badge_role)
            self.badge.setToolTip(f"{tip_text}\n\nHam çıktı:\n{raw}")
            self.badge.setVisible(True)
            _repolish(self.badge)
        else:
            self.badge.setVisible(False)

    # ------------------------------------------------------------------ eylemler
    def _copy_with_feedback(self, text: str, btn) -> None:
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        self.copy_requested.emit(text)
        old_icon = btn.icon()
        recolor_button(btn, "check", theme.SUCCESS, 18)
        QTimer.singleShot(1300, lambda b=btn: b.setIcon(old_icon) if b is not None else None)

    def _copy_latest(self) -> None:
        text = self.latest_edit.toPlainText().strip()
        if text:
            self._copy_with_feedback(text, self.copy_btn)
