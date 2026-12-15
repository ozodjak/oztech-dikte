"""Özel arayüz bileşenleri: mikrofon butonu, anahtarlar, kartlar, küçük yardımcılar."""
from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme


# --------------------------------------------------------------------------- basit yardımcılar

def make_label(text: str = "", role: str = "body", *, wrap: bool = False, align=None) -> QLabel:
    lbl = QLabel(text)
    lbl.setProperty("role", role)
    lbl.setWordWrap(wrap)
    if align is not None:
        lbl.setAlignment(align)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return lbl


def make_card(variant: str = "true") -> QFrame:
    frame = QFrame()
    frame.setProperty("card", variant)
    return frame


def make_divider() -> QFrame:
    line = QFrame()
    line.setProperty("divider", "true")
    line.setFixedHeight(1)
    return line


def make_button(text: str, *, variant: str | None = None, icon_name: str | None = None, icon_color: str | None = None, tooltip: str | None = None) -> QPushButton:
    btn = QPushButton(text)
    if variant:
        btn.setProperty("variant", variant)
    if icon_name:
        color = icon_color or ("#FFFFFF" if variant in ("primary", "send") else "#C6D1E8")
        btn.setIcon(icons.icon(icon_name, color, 18))
        btn.setIconSize(QSize(18, 18))
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def make_icon_button(icon_name: str, tooltip: str = "", *, color: str = "#9DAAC9", size: int = 18, button_size: int = 32) -> QPushButton:
    btn = QPushButton()
    btn.setProperty("variant", "icon")
    btn.setIcon(icons.icon(icon_name, color, size))
    btn.setIconSize(QSize(size, size))
    btn.setFixedSize(button_size, button_size)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def recolor_button(btn: QPushButton, icon_name: str, color: str, size: int = 18) -> None:
    btn.setIcon(icons.icon(icon_name, color, size))
    btn.setIconSize(QSize(size, size))


# --------------------------------------------------------------------------- anahtar (toggle)

class ToggleSwitch(QAbstractButton):
    """Modern açma/kapama anahtarı."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pos = 1.0 if checked else 0.0
        super().setChecked(checked)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    def _on_anim(self, value) -> None:
        self._pos = float(value)
        self.update()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        if checked == self.isChecked() and abs(self._pos - (1.0 if checked else 0.0)) < 0.01:
            return
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()
        super().setChecked(checked)

    def nextCheckState(self) -> None:  # noqa: N802
        self.setChecked(not self.isChecked())

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        track = QRectF(1, 2, w - 2, h - 4)
        off = QColor("#2A3858")
        on = QColor(theme.ACCENT)
        r = self._pos
        col = QColor(
            int(off.red() + (on.red() - off.red()) * r),
            int(off.green() + (on.green() - off.green()) * r),
            int(off.blue() + (on.blue() - off.blue()) * r),
        )
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        if r > 0.02:
            glow = QColor(theme.ACCENT)
            glow.setAlpha(int(55 * r))
            p.setBrush(glow)
            p.drawRoundedRect(track.adjusted(-2, -2, 2, 2), track.height() / 2 + 2, track.height() / 2 + 2)
            p.setBrush(col)
            p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        knob_d = h - 8
        knob_x = 4 + r * (w - 8 - knob_d)
        knob = QRectF(knob_x, 4, knob_d, knob_d)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawEllipse(knob.translated(0, 1))
        p.setBrush(QColor("#F8FAFF"))
        p.drawEllipse(knob)
        p.end()


# --------------------------------------------------------------------------- mikrofon butonu

class MicOrb(QPushButton):
    """Ana ekrandaki büyük mikrofon düğmesi: hazır / dinliyor / işleniyor durumları."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(190, 190)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet("background: transparent; border: none;")
        self._state = "ready"
        self._level = 0.0
        self._phase = 0.0
        self._hover = False
        self._timer_id = self.startTimer(33)
        self._t = 0.0
        self.setToolTip("Dikteyi başlat / durdur")

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self._phase = 0.0
            self.update()

    def state(self) -> str:
        return self._state

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def timerEvent(self, event) -> None:  # noqa: N802
        if self._state in ("recording", "processing"):
            self._t += 0.033
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        state = self._state
        enabled = self.isEnabled()

        if state == "recording":
            c1, c2 = QColor("#FF5E7D"), QColor("#FF9A62")
        elif state in ("processing", "loading"):
            c1, c2 = QColor("#5578FF"), QColor("#8B5CF6")
        else:
            c1, c2 = QColor("#5B7CFF"), QColor("#8A5CFF")
        if not enabled:
            c1, c2 = QColor("#2A3654"), QColor("#343D5C")

        base_r = 61.0
        if state == "recording":
            # ses seviyesine duyarlı dış halkalar
            for k in range(2):
                prog = (self._t * (0.9 + self._level * 0.6) + k * 0.5) % 1.0
                rr = base_r + 8 + prog * 25
                alpha = int((1.0 - prog) * (75 + 55 * self._level))
                pen = QPen(QColor(c1.red(), c1.green(), c1.blue(), max(0, alpha)))
                pen.setWidthF(2.2)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), rr, rr)
        elif state == "processing":
            prog = (self._t * 1.6) % 1.0
            pen = QPen(QColor(c1.red(), c1.green(), c1.blue(), 90))
            pen.setWidthF(2.2)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), base_r + 10, base_r + 10)

        # dış yumuşak hale
        halo = QRadialGradient(QPointF(cx, cy), base_r + 28)
        halo.setColorAt(0.0, QColor(c1.red(), c1.green(), c1.blue(), 70 if enabled else 30))
        halo.setColorAt(0.72, QColor(c2.red(), c2.green(), c2.blue(), 36 if enabled else 15))
        halo.setColorAt(1.0, QColor(c2.red(), c2.green(), c2.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(cx, cy), base_r + 28, base_r + 28)

        # ince dış çerçeve
        ring_col = QColor(255, 255, 255, 46 if enabled else 25)
        p.setPen(QPen(ring_col, 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), base_r + 9 + (2.0 if self._hover and enabled and state == "ready" else 0.0), base_r + 9 + (2.0 if self._hover and enabled and state == "ready" else 0.0))

        # ana daire
        r = base_r - (1.5 if self._hover and enabled else 0.0)
        grad = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        grad.setColorAt(0.0, c1.lighter(108) if enabled else c1)
        grad.setColorAt(1.0, c2.darker(104) if enabled else c2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(QPointF(cx, cy), r, r)

        # üst parlama
        gloss = QRadialGradient(QPointF(cx - r * 0.35, cy - r * 0.48), r * 0.9)
        gloss.setColorAt(0.0, QColor(255, 255, 255, 42))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(QBrush(gloss))
        p.drawEllipse(QPointF(cx, cy), r, r)

        if state in ("processing", "loading"):
            # dönen yay
            pen = QPen(QColor(255, 255, 255, 230))
            pen.setWidthF(3.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            rect = QRectF(cx - 22, cy - 22, 44, 44)
            start = int(-self._t * 360 * 1.6 * 16)
            p.drawArc(rect, start, 100 * 16)
            # ortada küçük mikrofon
            pen = QPen(QColor(255, 255, 255, 190))
            pen.setWidthF(2.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawRoundedRect(QRectF(cx - 4.5, cy - 10, 9, 14), 4.5, 4.5)
            p.drawArc(QRectF(cx - 9, cy - 5, 18, 18), 180 * 16, 180 * 16)
            p.drawLine(QPointF(cx, cy + 13), QPointF(cx, cy + 16))
        else:
            # mikrofon simgesi (vektörel)
            col = QColor("#FFFFFF") if enabled else QColor("#7C89A8")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            cap = QRectF(cx - 10.5, cy - 34, 21, 36)
            p.drawRoundedRect(cap, 10.5, 10.5)
            pen = QPen(col)
            pen.setWidthF(4.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            # U şeklindeki gövde
            arc_rect = QRectF(cx - 21, cy - 24, 42, 42)
            p.drawArc(arc_rect, 180 * 16, 180 * 16)
            p.drawLine(QPointF(cx, cy + 18), QPointF(cx, cy + 29))
            p.drawLine(QPointF(cx - 11.5, cy + 29), QPointF(cx + 11.5, cy + 29))
            if state == "recording":
                # küçük kırmızı nokta yerine beyaz halka: kayıt vurgusu
                pen = QPen(QColor(255, 255, 255, 110))
                pen.setWidthF(2.0)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy - 15), 43, 43)
        p.end()


# --------------------------------------------------------------------------- ayar satırı

class SettingRow(QWidget):
    """Sol tarafta başlık + açıklama, sağ tarafta kontrol içeren satır."""

    def __init__(self, title: str, description: str = "", control: QWidget | None = None, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 10)
        lay.setSpacing(18)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)
        self.title_label = make_label(title, "body-strong")
        text_col.addWidget(self.title_label)
        if description:
            self.desc_label = make_label(description, "muted", wrap=True)
            self.desc_label.setMaximumWidth(560)
            text_col.addWidget(self.desc_label)
        lay.addLayout(text_col, 1)
        if control is not None:
            control.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)


class HotkeyChip(QWidget):
    """Örn. [Ctrl+Space] Dikte başlat/durdur."""

    def __init__(self, keys: list[str], label: str, *, icon_name: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._label_text = label
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        self.set_keys(keys)

    def set_keys(self, keys: list[str]) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        if self._icon_name:
            ico = QLabel()
            ico.setPixmap(icons.pixmap(self._icon_name, "#7F90B5", 14))
            self._lay.addWidget(ico)
            self._lay.addSpacing(2)
        for i, key in enumerate(keys):
            if i > 0:
                plus = QLabel("+")
                plus.setStyleSheet(f"color: {theme.DIM}; font-size: 10px; font-weight: 700;")
                self._lay.addWidget(plus)
            k = make_label(key, "kbd")
            self._lay.addWidget(k)
        lbl = make_label(self._label_text, "muted")
        lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; margin-left: 4px;")
        self._lay.addWidget(lbl)
