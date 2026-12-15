"""Ekranın altında beliren, odak çalmayan kayıt / işlem / bildirim katmanı."""
from __future__ import annotations

import ctypes
import math
import random
import sys

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import icons, theme

CARD_W = 680
CARD_H = 100


class _Bars(QWidget):
    """Canlı ses seviyesi çubukları."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(88, 42)
        self._values = [0.0] * 18
        self._phase = 0.0
        self._recording = True
        self._color_a = QColor("#FF6B86")
        self._color_b = QColor("#FFA36B")

    def set_mode(self, recording: bool) -> None:
        self._recording = recording
        if recording:
            self._color_a, self._color_b = QColor("#FF6B86"), QColor("#FFA36B")
        else:
            self._color_a, self._color_b = QColor("#5578FF"), QColor("#8B5CF6")

    def push(self, level: float) -> None:
        vals = self._values[1:]
        target = max(0.03, min(1.0, level * 1.15)) * random.uniform(0.72, 1.0)
        vals.append(max(0.0, target))
        self._values = vals
        self.update()

    def animate_processing(self) -> None:
        self._phase += 0.11
        n = len(self._values)
        self._values = [0.16 + 0.14 * (0.5 + 0.5 * math.sin(self._phase + i * 0.55)) for i in range(n)]
        self.update()

    def reset(self) -> None:
        self._values = [0.0] * len(self._values)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = len(self._values)
        w, h = self.width(), self.height()
        gap = 2.5
        bw = (w - gap * (n - 1)) / n
        for i, v in enumerate(self._values):
            bh = max(4.0, v * (h - 4))
            x = i * (bw + gap)
            y = (h - bh) / 2
            t = i / max(1, n - 1)
            col = QColor(
                int(self._color_a.red() + (self._color_b.red() - self._color_a.red()) * t),
                int(self._color_a.green() + (self._color_b.green() - self._color_a.green()) * t),
                int(self._color_a.blue() + (self._color_b.blue() - self._color_a.blue()) * t),
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x, y, bw, bh), bw / 2, bw / 2)
        p.end()


class OverlayWindow(QWidget):
    stop_requested = Signal()
    cancel_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFixedSize(CARD_W, CARD_H + 8)

        self._state = "idle"
        self._level = 0.0
        self._timer = QElapsedTimer()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._on_toast_timeout)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(30, 18, 26, 30)
        lay.setSpacing(14)

        self._dot = _StatusDot()
        lay.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)
        self._title = QLabel("Dinliyorum…")
        self._title.setStyleSheet(f"color: {theme.TEXT_STRONG}; font-size: 14px; font-weight: 700; background: transparent;")
        top_row.addWidget(self._title)
        self._time_label = QLabel("00:00")
        self._time_label.setStyleSheet(f"color: {theme.MUTED}; font-family: '{theme.MONO_FONT}', Consolas, monospace; font-size: 11.5px; background: transparent;")
        top_row.addWidget(self._time_label)
        top_row.addStretch(1)
        text_col.addLayout(top_row)
        self._subtitle = QLabel("")
        self._subtitle.setStyleSheet(f"color: {theme.MUTED}; font-size: 11.5px; background: transparent;")
        text_col.addWidget(self._subtitle)
        lay.addLayout(text_col, 1)

        self._bars = _Bars()
        lay.addWidget(self._bars, 0, Qt.AlignmentFlag.AlignVCenter)

        self._stop_btn = QPushButton("Durdur")
        self._stop_btn.setProperty("variant", "overlay-stop")
        self._stop_btn.setIcon(icons.icon("stop", "#FFB3C2", 12))
        self._stop_btn.setIconSize(QSize(12, 12))
        self._stop_btn.setMinimumWidth(84)
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._stop_btn.setToolTip("Kaydı bitir ve yazıya dök")
        self._stop_btn.clicked.connect(self.stop_requested.emit)
        lay.addWidget(self._stop_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._cancel_btn = QPushButton()
        self._cancel_btn.setProperty("variant", "overlay")
        self._cancel_btn.setIcon(icons.icon("x", "#C6D1E8", 14))
        self._cancel_btn.setIconSize(QSize(14, 14))
        self._cancel_btn.setFixedSize(32, 32)
        self._cancel_btn.setStyleSheet("padding: 0px; border-radius: 16px;")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._cancel_btn.setToolTip("İptal et")
        self._cancel_btn.clicked.connect(self.cancel_requested.emit)
        lay.addWidget(self._cancel_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._tick = QTimer(self)
        self._tick.setInterval(33)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start()
        self._dot.set_state("idle")
        self.hide()

    # ------------------------------------------------------------------ dış API
    def show_recording(self, hotkey: str) -> None:
        self._toast_timer.stop()
        self._state = "recording"
        self._level = 0.0
        self._timer.restart()
        self._dot.set_state("recording")
        self._bars.set_mode(True)
        self._bars.reset()
        self._title.setText("Dinliyorum…")
        self._subtitle.setText(f"Otomatik yazıya dökülecek  •  Durdur: {hotkey}")
        self._time_label.setText("00:00")
        self._time_label.show()
        self._bars.show()
        self._stop_btn.show()
        self._cancel_btn.show()
        self._show_at_bottom()

    def show_processing(self, title: str = "Yazıya dökülüyor…", subtitle: str = "Yerel Whisper modeli çalışıyor") -> None:
        self._toast_timer.stop()
        self._state = "processing"
        self._dot.set_state("processing")
        self._bars.set_mode(False)
        self._title.setText(title)
        self._subtitle.setText(subtitle)
        self._time_label.setText("")
        self._time_label.hide()
        self._bars.show()
        self._stop_btn.hide()
        self._cancel_btn.hide()
        self._show_at_bottom()

    def show_toast(self, title: str, subtitle: str = "", kind: str = "success", duration_ms: int = 1500) -> None:
        self._state = "toast"
        self._dot.set_state(kind)
        self._title.setText(title)
        self._subtitle.setText(subtitle)
        self._time_label.hide()
        self._bars.hide()
        self._stop_btn.hide()
        self._cancel_btn.hide()
        self._show_at_bottom()
        self._toast_timer.start(max(400, duration_ms))

    def hide_now(self) -> None:
        self._toast_timer.stop()
        self._state = "idle"
        self.hide()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    # ------------------------------------------------------------------ iç işleyiş
    def _show_at_bottom(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            self.show()
            return
        geo = screen.availableGeometry()
        x = geo.x() + (geo.width() - self.width()) // 2
        y = geo.y() + geo.height() - self.height() - 22
        self.move(x, y)
        if not self.isVisible():
            self.show()
        self.raise_()

    def _on_tick(self) -> None:
        if not self.isVisible():
            return
        if self._state == "recording":
            ms = self._timer.elapsed()
            secs = ms // 1000
            self._time_label.setText(f"{secs // 60:02d}:{secs % 60:02d}")
            self._level *= 0.82
            self._bars.push(self._level)
            self._dot.pulse(self._level)
        elif self._state == "processing":
            self._bars.animate_processing()
            self._dot.tick()
        else:
            self._dot.tick()

    def _on_toast_timeout(self) -> None:
        if self._state == "toast":
            self._state = "idle"
            self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card = QRectF(10, 4, self.width() - 20, self.height() - 20)
        for i, alpha in ((7, 16), (5, 22), (3, 30), (1, 40)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRoundedRect(card.adjusted(-i, -i + 2, i, i + 2), 25 + i, 25 + i)
        p.setPen(QPen(QColor("#2A3A60"), 1.2))
        p.setBrush(QColor(13, 19, 36, 247))
        p.drawRoundedRect(card, 25, 25)
        grad = QColor("#FF6B86" if self._state == "recording" else theme.ACCENT)
        grad.setAlpha(50)
        p.setPen(QPen(grad, 1.0))
        p.drawRoundedRect(card.adjusted(1, 1, -1, -1), 24, 24)
        p.end()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if sys.platform == "win32":
            try:
                hwnd = int(self.winId())
                GWL_EXSTYLE = -20
                WS_EX_NOACTIVATE = 0x08000000
                WS_EX_TOOLWINDOW = 0x00000080
                user32 = ctypes.windll.user32
                style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            except Exception:
                pass


class _StatusDot(QWidget):
    """Kayıt / işlem / başarı / hata durumunu gösteren yuvarlak gösterge."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(38, 38)
        self._state = "idle"
        self._phase = 0.0
        self._pulse = 0.0

    def set_state(self, state: str) -> None:
        self._state = state
        self._phase = 0.0
        self.update()

    def pulse(self, level: float) -> None:
        self._pulse = max(level, self._pulse * 0.8)
        self.update()

    def tick(self) -> None:
        self._phase += 0.09
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2, self.height() / 2
        state = self._state
        if state == "recording":
            glow = QRadialGradient(QPointF(cx, cy), 19)
            glow.setColorAt(0.0, QColor(255, 94, 125, 110))
            glow.setColorAt(1.0, QColor(255, 94, 125, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx, cy), 19, 19)
            p.setBrush(QColor("#FF5E7D"))
            p.drawEllipse(QPointF(cx, cy), 9 + 2.5 * self._pulse, 9 + 2.5 * self._pulse)
        elif state == "processing":
            bg = QColor("#6B8CFF")
            bg.setAlpha(40)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawEllipse(QPointF(cx, cy), 18, 18)
            pen = QPen(QColor("#9DB4FF"))
            pen.setWidthF(2.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            rect = QRectF(cx - 10, cy - 10, 20, 20)
            p.drawArc(rect, int(-self._phase * 180 / math.pi * 16), 250 * 16)
        elif state in ("success", "error", "info"):
            col = {"success": theme.SUCCESS, "error": theme.DANGER, "info": theme.ACCENT}[state]
            bg = QColor(col)
            bg.setAlpha(38)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawEllipse(QPointF(cx, cy), 18, 18)
            icon_name = {"success": "check", "error": "alert", "info": "info"}[state]
            pm = icons.pixmap(icon_name, col, 18)
            p.drawPixmap(int(cx - 9), int(cy - 9), pm)
        else:
            p.setBrush(QColor("#22304F"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), 16, 16)
        p.end()
