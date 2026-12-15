"""Renk paleti, yazı tipleri ve uygulama geneli QSS."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

from core.paths import ASSETS_DIR

# --------------------------------------------------------------------------- palet
BG = "#0A0F1E"
SIDEBAR = "#0C1224"
CARD = "#11192C"
CARD_SOFT = "#0D1527"
BORDER = "#1E2B47"
BORDER_LIGHT = "#2A3A5E"
TEXT = "#E8EDF7"
TEXT_STRONG = "#F5F8FF"
MUTED = "#8E9CBB"
DIM = "#647391"
ACCENT = "#6B8CFF"
ACCENT_2 = "#8B5CF6"
ACCENT_SOFT = "#1A2748"
SUCCESS = "#34D399"
WARNING = "#FBBF24"
DANGER = "#FF6B81"
RECORD = "#FF5E7D"

DISPLAY_FONT = "Segoe UI Variable Display"
BODY_FONT = "Segoe UI Variable Text"
MONO_FONT = "Cascadia Mono"


def pick_fonts(app) -> tuple[str, str, str]:
    """Sistemde bulunan en iyi yazı tiplerini seçer ve uygulamaya uygular."""
    global DISPLAY_FONT, BODY_FONT, MONO_FONT
    try:
        available = set(QFontDatabase.families())
    except Exception:
        available = set()

    def pick(candidates: list[str], fallback: str) -> str:
        for c in candidates:
            if c in available:
                return c
        return fallback

    BODY_FONT = pick(["Segoe UI Variable Text", "Segoe UI", "Aptos", "Inter", "Arial"], "Segoe UI")
    DISPLAY_FONT = pick(["Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI", "Arial"], BODY_FONT)
    MONO_FONT = pick(["Cascadia Mono", "Cascadia Code", "Consolas", "Courier New"], "Consolas")
    f = QFont(BODY_FONT)
    f.setPointSizeF(10.0)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(f)
    return DISPLAY_FONT, BODY_FONT, MONO_FONT


def build_stylesheet() -> str:
    assets = ASSETS_DIR.as_posix()
    return f"""
* {{
    outline: 0;
}}
QWidget {{
    color: {TEXT};
}}
QMainWindow, QWidget#root {{
    background: {BG};
}}
QWidget#sidebar {{
    background: {SIDEBAR};
    border-right: 1px solid {BORDER};
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QWidget#transparent {{
    background: transparent;
}}

/* ---------- yazılar ---------- */
QLabel[role="brand"] {{
    font-family: "{DISPLAY_FONT}";
    font-size: 20px;
    font-weight: 700;
    color: {TEXT_STRONG};
}}
QLabel[role="h1"] {{
    font-family: "{DISPLAY_FONT}";
    font-size: 27px;
    font-weight: 700;
    color: {TEXT_STRONG};
}}
QLabel[role="h2"] {{
    font-family: "{DISPLAY_FONT}";
    font-size: 16px;
    font-weight: 700;
    color: {TEXT_STRONG};
}}
QLabel[role="h3"] {{
    font-family: "{DISPLAY_FONT}";
    font-size: 13.5px;
    font-weight: 700;
    color: {TEXT_STRONG};
}}
QLabel[role="subtitle"] {{
    font-size: 13px;
    color: {MUTED};
}}
QLabel[role="muted"] {{
    font-size: 12px;
    color: {MUTED};
}}
QLabel[role="tiny"] {{
    font-size: 11px;
    color: {DIM};
}}
QLabel[role="body"] {{
    font-size: 13px;
    color: {TEXT};
}}
QLabel[role="body-strong"] {{
    font-size: 13px;
    font-weight: 600;
    color: {TEXT_STRONG};
}}
QLabel[role="section"] {{
    font-size: 11px;
    font-weight: 700;
    color: #7F90B5;
}}
QLabel[role="accent"] {{
    font-size: 12px;
    font-weight: 600;
    color: {ACCENT};
}}
QLabel[role="success"] {{
    font-size: 12px;
    font-weight: 600;
    color: {SUCCESS};
}}
QLabel[role="danger"] {{
    font-size: 12px;
    font-weight: 600;
    color: {DANGER};
}}
QLabel[role="warning"] {{
    font-size: 12px;
    font-weight: 600;
    color: {WARNING};
}}
QLabel[role="chip"] {{
    background: #17223C;
    border: 1px solid #253556;
    border-radius: 11px;
    padding: 5px 11px;
    font-size: 11.5px;
    font-weight: 600;
    color: #B9C6E4;
}}
QLabel[role="kbd"] {{
    background: #18233E;
    border: 1px solid #2C3D63;
    border-bottom: 2px solid #2C3D63;
    border-radius: 6px;
    padding: 2px 7px;
    font-family: "{MONO_FONT}";
    font-size: 11px;
    font-weight: 600;
    color: #D7E1FA;
}}
QLabel[role="badge"] {{
    background: #16352F;
    border: 1px solid #1F5A4C;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
    color: {SUCCESS};
}}
QLabel[role="badge-warn"] {{
    background: #3A2F16;
    border: 1px solid #66501E;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
    color: {WARNING};
}}
QLabel[role="badge-ai"] {{
    background: #27204D;
    border: 1px solid #3E3277;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
    color: #C4B5FD;
}}

/* ---------- kartlar ---------- */
QFrame[card="true"] {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 18px;
}}
QFrame[card="soft"] {{
    background: {CARD_SOFT};
    border: 1px solid #1A2540;
    border-radius: 14px;
}}
QFrame[card="info"] {{
    background: #131C36;
    border: 1px solid #26365C;
    border-radius: 14px;
}}
QFrame[card="warn"] {{
    background: #2A2213;
    border: 1px solid #54441E;
    border-radius: 14px;
}}
QFrame[card="success"] {{
    background: #10261F;
    border: 1px solid #1D4A3B;
    border-radius: 14px;
}}
QFrame[card="error"] {{
    background: #2C1720;
    border: 1px solid #5A2938;
    border-radius: 14px;
}}
QFrame[divider="true"] {{
    background: {BORDER};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}
QFrame[hero="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #131C34, stop:0.55 #11192C, stop:1 #171A38);
    border: 1px solid #26345A;
    border-radius: 22px;
}}

/* ---------- düğmeler ---------- */
QPushButton {{
    background: #18233D;
    border: 1px solid #28385A;
    border-radius: 10px;
    padding: 9px 16px;
    color: {TEXT};
    font-size: 13px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: #202E4D;
    border-color: #3A4D78;
}}
QPushButton:pressed {{
    background: #131C32;
}}
QPushButton:disabled {{
    background: #11192B;
    border-color: #1A2540;
    color: #566584;
}}
QPushButton[variant="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5578FF, stop:1 #7C5CFF);
    border: none;
    color: #FFFFFF;
    padding: 10px 18px;
}}
QPushButton[variant="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6788FF, stop:1 #8D70FF);
}}
QPushButton[variant="primary"]:pressed {{
    background: #4A68E6;
}}
QPushButton[variant="primary"]:disabled {{
    background: #232C48;
    color: #63718F;
}}
QPushButton[variant="ghost"] {{
    background: transparent;
    border: none;
    color: #A4B1CE;
    padding: 7px 10px;
    font-weight: 600;
}}
QPushButton[variant="ghost"]:hover {{
    background: #18223A;
    color: {TEXT_STRONG};
}}
QPushButton[variant="ghost"]:pressed {{
    background: #111A2E;
}}
QPushButton[variant="ghost"]:disabled {{
    color: #4C5A78;
    background: transparent;
}}
QPushButton[variant="danger"] {{
    background: transparent;
    border: none;
    color: #C98A98;
    padding: 7px 10px;
    font-weight: 600;
}}
QPushButton[variant="danger"]:hover {{
    background: #331725;
    color: #FF8FA3;
}}
QPushButton[variant="icon"] {{
    background: transparent;
    border: none;
    border-radius: 8px;
    padding: 6px;
}}
QPushButton[variant="icon"]:hover {{
    background: #1C2944;
}}
QPushButton[variant="icon"]:pressed {{
    background: #131D33;
}}
QPushButton[variant="send"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #5578FF, stop:1 #8B5CF6);
    border: none;
    border-radius: 21px;
    padding: 0px;
}}
QPushButton[variant="send"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6A89FF, stop:1 #9B72FF);
}}
QPushButton[variant="send"]:disabled {{
    background: #222C49;
}}
QPushButton[variant="pill"] {{
    background: #16213A;
    border: 1px solid #26375B;
    border-radius: 16px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
    color: #C3CFE9;
}}
QPushButton[variant="pill"]:hover {{
    background: #1E2C4D;
    border-color: #3E5484;
    color: white;
}}
QPushButton[variant="suggest"] {{
    background: #0E162A;
    border: 1px solid #22304F;
    border-radius: 12px;
    padding: 10px 13px;
    font-size: 12.5px;
    font-weight: 500;
    color: #C0CCE6;
    text-align: left;
}}
QPushButton[variant="suggest"]:hover {{
    background: #16223E;
    border-color: #3B5287;
    color: white;
}}
QPushButton[variant="overlay"] {{
    background: #1A2540;
    border: 1px solid #2E3F66;
    border-radius: 15px;
    padding: 6px 13px;
    font-size: 12px;
    font-weight: 600;
    color: #D9E2F7;
}}
QPushButton[variant="overlay"]:hover {{
    background: #243354;
    border-color: #42588C;
}}
QPushButton[variant="overlay-stop"] {{
    background: #3D1E2C;
    border: 1px solid #6C2E45;
    border-radius: 15px;
    padding: 6px 13px;
    font-size: 12px;
    font-weight: 700;
    color: #FFC0CC;
}}
QPushButton[variant="overlay-stop"]:hover {{
    background: #522539;
}}

/* ---------- navigasyon ---------- */
QPushButton[nav="true"] {{
    background: transparent;
    border: none;
    border-radius: 11px;
    text-align: left;
    padding: 11px 14px;
    color: #93A2C2;
    font-size: 13.5px;
    font-weight: 600;
}}
QPushButton[nav="true"]:hover {{
    background: #131C33;
    color: #DCE5F8;
}}
QPushButton[nav="true"]:checked {{
    background: #182442;
    color: #FFFFFF;
}}

/* ---------- giriş alanları ---------- */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: #0B1222;
    border: 1px solid #22304E;
    border-radius: 10px;
    padding: 9px 12px;
    color: {TEXT};
    font-size: 13px;
    selection-background-color: #4F73F5;
    selection-color: #FFFFFF;
}}
QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover, QComboBox:hover {{
    border-color: #2E4068;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{
    border: 1px solid #6B8CFF;
    background: #0C1426;
}}
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {{
    color: #5F6E8F;
    background: #0E1525;
    border-color: #1B2740;
}}
QLineEdit[invalid="true"] {{
    border: 1px solid #B34860;
}}
QComboBox {{
    padding-right: 30px;
}}
QComboBox::drop-down {{
    border: none;
    width: 28px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox::down-arrow {{
    image: url({assets}/chevron_down.svg);
    width: 14px;
    height: 14px;
}}
QComboBox QAbstractItemView {{
    background: #111A2E;
    border: 1px solid #2A3A5E;
    padding: 5px;
    outline: 0;
    color: {TEXT};
    selection-background-color: #22365F;
    selection-color: #FFFFFF;
}}
QComboBox QAbstractItemView::item {{
    min-height: 28px;
    padding: 4px 8px;
}}
QPlainTextEdit#chatInput {{
    background: transparent;
    border: none;
    padding: 2px;
    font-size: 13.5px;
}}
QPlainTextEdit#latestText {{
    background: transparent;
    border: none;
    padding: 0px;
    font-size: 14px;
    color: {TEXT_STRONG};
}}
QPlainTextEdit#promptEdit {{
    padding: 9px 12px;
}}
QTextBrowser {{
    background: transparent;
    border: none;
    padding: 0px;
    color: {TEXT};
    selection-background-color: #3E5FC2;
}}

/* ---------- sohbet ---------- */
QFrame[bubble="user"] {{
    background: #223B78;
    border: 1px solid #31519B;
    border-radius: 17px;
}}
QFrame[bubble="assistant"] {{
    background: #121B30;
    border: 1px solid #202D4B;
    border-radius: 17px;
}}
QScrollArea#chatScroll {{
    background: transparent;
    border: none;
}}
QFrame#composer {{
    background: #111A2E;
    border: 1px solid #243354;
    border-radius: 18px;
}}
QFrame#composer[focused="true"] {{
    border: 1px solid #5578FF;
    background: #121C33;
}}
QFrame#settingsBar {{
    background: #0C1324;
    border-top: 1px solid {BORDER};
}}
QFrame#sideStatus {{
    background: #111A2E;
    border: 1px solid #1E2B47;
    border-radius: 13px;
}}

/* ---------- ilerleme / kaydırma ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 0px 2px 0px;
}}
QScrollBar::handle:vertical {{
    background: #273555;
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: #364A75;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    background: transparent;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    height: 0px;
}}

/* ---------- menü / ipucu / mesaj kutuları ---------- */
QMenu {{
    background: #111A2E;
    border: 1px solid #29395D;
    padding: 6px;
    color: {TEXT};
    font-size: 13px;
}}
QMenu::item {{
    padding: 8px 26px 8px 14px;
    border-radius: 7px;
}}
QMenu::item:selected {{
    background: #223252;
    color: white;
}}
QMenu::separator {{
    height: 1px;
    background: #263554;
    margin: 5px 8px;
}}
QToolTip {{
    background: #18223A;
    color: {TEXT};
    border: 1px solid #31446B;
    padding: 6px 9px;
    font-size: 12px;
}}
QMessageBox {{
    background: #101828;
}}
QMessageBox QLabel {{
    color: {TEXT};
    font-size: 13px;
}}
"""
