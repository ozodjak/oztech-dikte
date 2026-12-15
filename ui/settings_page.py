"""Ayarlar sayfası: yalnızca dikte uygulamasına ait seçenekler."""
from __future__ import annotations

import logging
import threading
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core import api_stt, router, secret_store
from core.audio import list_input_devices
from core.config import HOTKEY_CHOICES, LANGUAGES, AppConfig
from core.oauth_openrouter import OAuthError, OpenRouterOAuth
from . import icons, theme
from .widgets import SettingRow, ToggleSwitch, make_button, make_divider, make_label

log = logging.getLogger("dikte.settings")


class _ApiSignals(QObject):
    oauth_done = Signal(bool, str)
    test_done = Signal(bool, str)

_SILENCE_OPTIONS = [
    (1.0, "1,0 saniye (hızlı)"),
    (1.6, "1,6 saniye (önerilen)"),
    (2.2, "2,2 saniye"),
    (3.0, "3,0 saniye"),
    (4.0, "4,0 saniye (daha rahat)"),
]


class SettingsPage(QWidget):
    save_requested = Signal(object)
    quit_requested = Signal()

    def __init__(self, cfg: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cfg = cfg.copy()
        self._loading = True
        self._dirty = False
        self._loaded_keys: dict[str, str] = {}
        self._oauth_running = False
        self._test_running = False
        self._api_signals = _ApiSignals(self)
        self._api_signals.oauth_done.connect(self._on_oauth_done)
        self._api_signals.test_done.connect(self._on_test_done)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll, 1)

        holder = QWidget()
        holder.setObjectName("transparent")
        holder_l = QHBoxLayout(holder)
        holder_l.setContentsMargins(34, 28, 34, 32)
        holder_l.addStretch(1)
        content = QWidget()
        content.setObjectName("transparent")
        content.setMaximumWidth(980)
        content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        holder_l.addWidget(content, 40)
        holder_l.addStretch(1)
        scroll.setWidget(holder)

        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(18)

        header = QVBoxLayout()
        header.setSpacing(5)
        header.addWidget(make_label("Ayarlar", "h1"))
        header.addWidget(make_label("Dikteyi kendinize göre ayarlayın. Yapılan değişiklikler alttaki düğmeyle kaydedilir.", "subtitle"))
        lay.addLayout(header)

        # ============================================================ DİKTE
        card, body = self._section("Dikte", "mic", "#8FB0FF", "#182444")
        lay.addWidget(card)

        self.mic_combo = QComboBox()
        self.mic_combo.setMinimumWidth(290)
        self.mic_refresh_btn = make_button("", variant="icon", icon_name="refresh", icon_color="#9DAAC9", tooltip="Mikrofon listesini yenile")
        self.mic_refresh_btn.setFixedSize(38, 38)
        self.mic_refresh_btn.clicked.connect(lambda: self._refresh_devices())
        mic_ctrl = QWidget()
        ml = QHBoxLayout(mic_ctrl)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        ml.addWidget(self.mic_combo)
        ml.addWidget(self.mic_refresh_btn)
        body.addWidget(SettingRow("Mikrofon", "Konuşmalarınızı dinleyecek aygıt. Önerilen: sistem varsayılanı.", mic_ctrl))
        body.addWidget(make_divider())

        self.hk_combo = QComboBox()
        self.hk_combo.setMinimumWidth(200)
        for hk in HOTKEY_CHOICES:
            self.hk_combo.addItem(hk, hk)
        body.addWidget(SettingRow("Dikte kısayolu", "Bu kısayol tüm uygulamalarda çalışır: basın, konuşun, tekrar basın (veya susun). Çakışma olursa farklı bir kombinasyon seçin.", self.hk_combo))
        body.addWidget(make_divider())

        self.lang_combo = QComboBox()
        self.lang_combo.setMinimumWidth(190)
        for key, label in LANGUAGES.items():
            self.lang_combo.addItem(label, key)
        body.addWidget(SettingRow("Dikte dili", "Türkçe önerilir. Otomatik algıla, Türkçe ve İngilizce karışık konuşmalarda işe yarar.", self.lang_combo))
        body.addWidget(make_divider())

        self.auto_stop_switch = ToggleSwitch()
        body.addWidget(SettingRow("Sessizlikte otomatik durdur", "Konuşmayı bıraktığınızda kayıt kendiliğinden biter ve yazıya dökülür. Kapatırsanız kaydı kısayolla veya Durdur düğmesiyle bitirirsiniz.", self.auto_stop_switch))
        self.silence_combo = QComboBox()
        self.silence_combo.setMinimumWidth(220)
        body.addWidget(SettingRow("Sessizlik süresi", "Ne kadar sessiz kalınca kaydın duracağı. Cümle aralarında düşünüyorsanız süreyi artırın.", self.silence_combo))
        body.addWidget(make_divider())

        self.paste_switch = ToggleSwitch()
        body.addWidget(
            SettingRow(
                "Dikte sonrası otomatik yapıştır",
                "Metin, imlecin bulunduğu uygulamaya (Not Defteri, tarayıcı, Word, sohbet kutusu, e-posta…) anında yapıştırılır. Kapalıysa metin panoya kopyalanır.",
                self.paste_switch,
            )
        )
        body.addWidget(make_divider())

        self.correct_switch = ToggleSwitch()
        body.addWidget(
            SettingRow(
                "Hızlı yazım kuralları",
                "Sık yapılan Türkçe yazım yanlışlarını (herkez → herkes, yanlız → yalnız, farketmez → fark etmez…), "
                "bitişik/ayrı yazım hatalarını ve noktalama boşluklarını anında düzeltir. Yerel temizleme açıkken de önce bu kurallar uygulanır.",
                self.correct_switch,
            )
        )
        body.addWidget(make_divider())

        self.cleanup_switch = ToggleSwitch()
        body.addWidget(
            SettingRow(
                "Yerel yapay zekâ ile temizle",
                "Konuşmadaki dolgu sözcüklerini ('ee', 'yani', 'hani', 'şey'…), tekrarları ve yarım kalmış ifadeleri temizler; "
                "noktalama, büyük harf ve yanlış duyulmuş özel adları düzeltir. Model (Qwen3 4B) bu bilgisayarda çalışır; internet veya hesap gerekmez. "
                "Model yüklenemezse metin kaybolmaz; hızlı kurallar uygulanır.",
                self.cleanup_switch,
            )
        )
        body.addWidget(make_divider())

        self.vocab_edit = QLineEdit()
        self.vocab_edit.setPlaceholderText("Örn: Oztech, Fried Chicko, Odoo, e-fatura")
        self.vocab_edit.setClearButtonEnabled(True)
        vocab_col = QVBoxLayout()
        vocab_col.setContentsMargins(0, 4, 0, 8)
        vocab_col.setSpacing(5)
        vocab_col.addWidget(make_label("Özel sözcükler ve terimler", "body-strong"))
        vocab_col.addWidget(make_label("Sık kullandığınız marka, kişi ve terim adlarını virgülle ayırın. Hem konuşma tanımada hem düzeltmede doğru yazılmaları için kullanılır.", "muted", wrap=True))
        vocab_col.addWidget(self.vocab_edit)
        body.addLayout(vocab_col)
        body.addWidget(make_divider())

        self.beep_switch = ToggleSwitch()
        body.addWidget(SettingRow("Sesli geri bildirim", "Kayıt başlarken ve biterken kısa bir onay sesi çalar.", self.beep_switch))

        # ============================================================ API (BULUT)
        card_api, body_api = self._section("API (bulut) — isteğe bağlı", "sparkles", "#D8C7FF", "#221D45")
        lay.addWidget(card_api)

        self.api_mode_combo = QComboBox()
        self.api_mode_combo.setMinimumWidth(290)
        for key in ("auto", "local", "api"):
            self.api_mode_combo.addItem(router.MODE_LABELS[key], key)
        body_api.addWidget(SettingRow(
            "Dikte modu",
            "Otomatik: önce bu bilgisayardaki yerel model kullanılır; model yoksa, hazır değilse veya başarısız olursa API'ye geçilir. "
            "Yalnızca yerel: ses cihazdan çıkmaz. Yalnızca API: ses seçilen sağlayıcıya gönderilir.",
            self.api_mode_combo,
        ))
        body_api.addWidget(make_divider())

        self.api_provider_combo = QComboBox()
        self.api_provider_combo.setMinimumWidth(290)
        for pid in router.PROVIDER_ORDER:
            spec = api_stt.PROVIDERS[pid]
            self.api_provider_combo.addItem(spec.label, pid)
        body_api.addWidget(SettingRow(
            "Sağlayıcı",
            "API ile dikte için bulut sağlayıcı: DeepSeek ASR, Groq, OpenAI, OpenRouter veya OpenAI uyumlu kendi sunucunuz.",
            self.api_provider_combo,
        ))
        body_api.addWidget(make_divider())

        self.api_model_combo = QComboBox()
        self.api_model_combo.setMinimumWidth(290)
        self.api_model_combo.setEditable(True)
        body_api.addWidget(SettingRow(
            "Dikte modeli",
            "Boş bırakılırsa sağlayıcının önerilen modeli kullanılır. Özel sağlayıcıda model adı zorunludur.",
            self.api_model_combo,
        ))
        body_api.addWidget(make_divider())

        self.api_base_edit = QLineEdit()
        self.api_base_edit.setMinimumWidth(290)
        self.api_base_edit.setPlaceholderText("https://sunucu-adresiniz/v1")
        self.api_base_row = SettingRow(
            "Sunucu adresi",
            "Yalnızca özel (OpenAI uyumlu) sağlayıcı için: /audio/transcriptions ve /chat/completions uç noktalarını sunan sunucunuzun temel adresi.",
            self.api_base_edit,
        )
        body_api.addWidget(self.api_base_row)
        body_api.addWidget(make_divider())

        self.api_key_edit = QLineEdit()
        self.api_key_edit.setMinimumWidth(290)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("API anahtarını buraya yapıştırın")
        body_api.addWidget(SettingRow(
            "API anahtarı",
            "Anahtar işletim sisteminin güvenli kasasında (macOS Anahtar Zinciri / Windows Kimlik Bilgileri) saklanır; ayar dosyasına yazılmaz.",
            self.api_key_edit,
        ))
        body_api.addWidget(make_divider())

        api_actions = QWidget()
        aa = QHBoxLayout(api_actions)
        aa.setContentsMargins(0, 0, 0, 0)
        aa.setSpacing(8)
        self.oauth_btn = make_button("OpenRouter ile giriş yap", variant="ghost", icon_name="external", icon_color="#C4B5FD")
        self.oauth_btn.clicked.connect(self._on_oauth_clicked)
        aa.addWidget(self.oauth_btn)
        self.test_btn = make_button("Bağlantıyı test et", variant="ghost", icon_name="check", icon_color="#9DAAC9")
        self.test_btn.clicked.connect(self._on_test_connection)
        aa.addWidget(self.test_btn)
        body_api.addWidget(SettingRow(
            "Bağlantı",
            "OpenRouter hesabınızla tarayıcıdan güvenli giriş yapabilir veya anahtarı elle girebilirsiniz. Test, sağlayıcıya kısa bir deneme isteği gönderir (önemsiz ücret).",
            api_actions,
        ))
        self.api_status_label = make_label("", "muted", wrap=True)
        body_api.addWidget(self.api_status_label)
        self.api_info_label = make_label("", "tiny", wrap=True)
        body_api.addWidget(self.api_info_label)
        body_api.addWidget(make_divider())

        self.api_fallback_switch = ToggleSwitch()
        body_api.addWidget(SettingRow(
            "Yerel model yoksa/başarısızsa API'ye geç",
            "Yalnızca 'Otomatik' modda geçerlidir. Yerel model hazır değilse veya başarısız olursa ses kaydı seçilen API sağlayıcısına gönderilir.",
            self.api_fallback_switch,
        ))
        body_api.addWidget(make_divider())
        self.api_cleanup_switch = ToggleSwitch()
        body_api.addWidget(SettingRow(
            "Temizlemeyi API ile yap",
            "Yerel Qwen3 temizleme modeli yoksa veya kullanılamıyorsa dikte sonrası temizleme (dolgu sözcükleri, noktalama) sağlayıcının sohbet modeliyle yapılır. 'Yalnızca yerel' modda kullanılmaz.",
            self.api_cleanup_switch,
        ))
        body_api.addWidget(make_divider())
        self.api_chat_edit = QLineEdit()
        self.api_chat_edit.setMinimumWidth(290)
        self.api_chat_edit.setPlaceholderText("Boş = sağlayıcının varsayılan sohbet modeli")
        body_api.addWidget(SettingRow(
            "API düzeltme modeli (isteğe bağlı)",
            "API ile temizlemede kullanılacak sohbet modeli. Boşsa sağlayıcı için önerilen model kullanılır; özel sağlayıcıda doldurulması gerekir.",
            self.api_chat_edit,
        ))

        # ============================================================ UYGULAMA
        card3, body3 = self._section("Uygulama", "settings", "#9DB4FF", "#182444")
        lay.addWidget(card3)

        self.autostart_switch = ToggleSwitch()
        body3.addWidget(SettingRow("Windows açılışında başlat", "Bilgisayar açıldığında Dikte sistem tepsisinde sessizce başlar; kısayol hemen kullanılabilir olur.", self.autostart_switch))
        body3.addWidget(make_divider())
        self.tray_switch = ToggleSwitch()
        body3.addWidget(SettingRow("Kapatınca sistem tepsisine küçült", "Kapat düğmesi uygulamayı tamamen kapatmaz; kısayol çalışmaya devam eder. Tamamen çıkmak için sistem tepsisindeki 'Çıkış'ı kullanın.", self.tray_switch))
        body3.addWidget(make_divider())
        quit_ctrl = make_button("Uygulamadan çık", variant="danger", icon_name="power", icon_color="#E6A0AF")
        quit_ctrl.clicked.connect(self.quit_requested.emit)
        body3.addWidget(SettingRow("Dikteyi tamamen kapat", "Sistem tepsisindeki simge ve kısayol kaldırılır. Masaüstündeki kısayoldan yeniden başlatabilirsiniz.", quit_ctrl))

        # gizlilik notu
        note = QFrame()
        note.setProperty("card", "soft")
        nl = QHBoxLayout(note)
        nl.setContentsMargins(16, 12, 16, 12)
        nl.setSpacing(11)
        n_ico = QLabel()
        n_ico.setPixmap(icons.pixmap("shield", theme.SUCCESS, 20))
        n_ico.setFixedSize(36, 36)
        n_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        n_ico.setStyleSheet("background: #10261F; border-radius: 10px;")
        nl.addWidget(n_ico, 0, Qt.AlignmentFlag.AlignTop)
        self.privacy_note_label = make_label("", "muted", wrap=True)
        nl.addWidget(self.privacy_note_label, 1)
        lay.addWidget(note)
        lay.addStretch(1)

        # ============================================================ alt kaydetme çubuğu
        bar = QFrame()
        bar.setObjectName("settingsBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(34, 12, 34, 12)
        bl.setSpacing(10)
        self.save_status = make_label("Tüm değişiklikler kaydedildi", "muted")
        bl.addWidget(self.save_status, 1)
        self.revert_btn = make_button("Sıfırla", variant="ghost", icon_name="undo", icon_color="#9DAAC9")
        self.revert_btn.clicked.connect(self._revert)
        self.revert_btn.setEnabled(False)
        bl.addWidget(self.revert_btn)
        self.save_btn = make_button("Değişiklikleri Kaydet", variant="primary", icon_name="check", icon_color="#FFFFFF")
        self.save_btn.clicked.connect(self._save)
        self.save_btn.setEnabled(False)
        bl.addWidget(self.save_btn)
        root.addWidget(bar)

        self._connect_dirty_tracking()
        self.apply_config(cfg)

    # ------------------------------------------------------------------ inşa yardımcıları
    def _section(self, title: str, icon_name: str, color: str, bg: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setProperty("card", "true")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(icons.pixmap(icon_name, color, 20))
        ico.setFixedSize(36, 36)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setStyleSheet(f"background: {bg}; border-radius: 10px;")
        head.addWidget(ico)
        head.addWidget(make_label(title, "h2"))
        head.addStretch(1)
        lay.addLayout(head)
        lay.addSpacing(6)
        return card, lay

    def _connect_dirty_tracking(self) -> None:
        for w in (self.mic_combo, self.hk_combo, self.lang_combo, self.silence_combo, self.api_mode_combo, self.api_provider_combo):
            w.currentIndexChanged.connect(self._mark_dirty)
        for w in (
            self.auto_stop_switch, self.paste_switch, self.correct_switch, self.cleanup_switch, self.beep_switch,
            self.autostart_switch, self.tray_switch, self.api_fallback_switch, self.api_cleanup_switch,
        ):
            w.toggled.connect(self._mark_dirty)
        for w in (self.vocab_edit, self.api_base_edit, self.api_key_edit, self.api_chat_edit):
            w.textChanged.connect(self._mark_dirty)
        self.api_model_combo.currentTextChanged.connect(self._mark_dirty)
        self.auto_stop_switch.toggled.connect(self._on_auto_stop_toggled)
        self.api_mode_combo.currentIndexChanged.connect(self._on_api_mode_changed)
        self.api_provider_combo.currentIndexChanged.connect(self._on_api_provider_changed)

    # ------------------------------------------------------------------ yükleme
    def apply_config(self, cfg: AppConfig) -> None:
        self.cfg = cfg.copy()
        self._loading = True
        self._refresh_devices(select=self.cfg.mic_device)
        self._fill_combo(self.hk_combo, self.cfg.hotkey_dictation)
        self._fill_combo(self.lang_combo, self.cfg.language)
        self._fill_silence_combo(self.cfg.silence_seconds)
        self.auto_stop_switch.setChecked(bool(self.cfg.auto_stop))
        self.silence_combo.setEnabled(bool(self.cfg.auto_stop))
        self.paste_switch.setChecked(bool(self.cfg.auto_paste))
        self.correct_switch.setChecked(bool(self.cfg.auto_correct))
        self.cleanup_switch.setChecked(bool(self.cfg.cleanup_enabled))
        self.beep_switch.setChecked(bool(self.cfg.beep))
        self.autostart_switch.setChecked(bool(self.cfg.start_with_windows))
        self.tray_switch.setChecked(bool(self.cfg.minimize_to_tray))
        self.vocab_edit.setText(self.cfg.custom_vocab)
        # ---- API alanları
        self._fill_combo(self.api_mode_combo, self.cfg.dictation_mode)
        self._fill_combo(self.api_provider_combo, self.cfg.api_provider)
        self._refresh_api_fields(self.cfg.api_provider, model=self.cfg.api_model, load_key=True)
        self.api_base_edit.setText(self.cfg.api_base_url)
        self.api_chat_edit.setText(self.cfg.api_chat_model)
        self.api_fallback_switch.setChecked(bool(self.cfg.api_fallback))
        self.api_cleanup_switch.setChecked(bool(self.cfg.api_cleanup))
        self.api_status_label.setText("")
        self.api_status_label.setProperty("role", "muted")
        self._repolish(self.api_status_label)
        self._update_api_controls_state()
        self._update_privacy_note(self.cfg.dictation_mode)
        self.save_status.setText("Tüm değişiklikler kaydedildi")
        self.save_status.setProperty("role", "muted")
        self._repolish(self.save_status)
        self._loading = False
        self._set_dirty(False)

    def _fill_combo(self, combo: QComboBox, value: Any) -> None:
        idx = combo.findData(value)
        if idx < 0:
            combo.addItem(str(value), value)
            idx = combo.count() - 1
        combo.setCurrentIndex(idx)

    def _fill_silence_combo(self, current: float) -> None:
        self.silence_combo.blockSignals(True)
        self.silence_combo.clear()
        options = list(_SILENCE_OPTIONS)
        try:
            current = round(float(current), 1)
        except Exception:
            current = 1.6
        if current not in [o[0] for o in options]:
            options.append((current, f"{current:.1f} saniye".replace(".", ",")))
            options.sort(key=lambda o: o[0])
        for val, label in options:
            self.silence_combo.addItem(label, val)
        self.silence_combo.setCurrentIndex(max(0, self.silence_combo.findData(current)))
        self.silence_combo.blockSignals(False)

    def _refresh_devices(self, select: str | None = None) -> None:
        if select is None:
            select = self.mic_combo.currentData() if self.mic_combo.count() else self.cfg.mic_device
        prev_loading = self._loading
        self._loading = True
        self.mic_combo.clear()
        self.mic_combo.addItem("Sistem varsayılanı (önerilen)", "")
        found = False
        for d in list_input_devices():
            self.mic_combo.addItem(d["name"], d["name"])
            if d["name"] == select:
                found = True
        if select and not found:
            self.mic_combo.addItem(f"{select} (şu an bağlı değil)", select)
        idx = self.mic_combo.findData(select or "")
        self.mic_combo.setCurrentIndex(max(0, idx))
        self._loading = prev_loading

    def _on_auto_stop_toggled(self, checked: bool) -> None:
        if not self._loading:
            self.silence_combo.setEnabled(bool(checked))

    # ------------------------------------------------------------------ kirli / kaydet
    def _mark_dirty(self, *args) -> None:
        if self._loading:
            return
        self._set_dirty(True)

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = dirty
        self.save_btn.setEnabled(dirty)
        self.revert_btn.setEnabled(dirty)
        self.save_status.setText("Kaydedilmemiş değişiklikler var" if dirty else "Tüm değişiklikler kaydedildi")
        self.save_status.setProperty("role", "warning" if dirty else "muted")
        self._repolish(self.save_status)

    def _revert(self) -> None:
        self.apply_config(self.cfg)

    def _build_draft(self) -> AppConfig:
        draft = self.cfg.copy()
        draft.mic_device = self.mic_combo.currentData() or ""
        draft.hotkey_dictation = self.hk_combo.currentData()
        draft.language = self.lang_combo.currentData()
        draft.auto_stop = self.auto_stop_switch.isChecked()
        draft.silence_seconds = float(self.silence_combo.currentData())
        draft.auto_paste = self.paste_switch.isChecked()
        draft.auto_correct = self.correct_switch.isChecked()
        draft.cleanup_enabled = self.cleanup_switch.isChecked()
        draft.custom_vocab = self.vocab_edit.text().strip()
        draft.beep = self.beep_switch.isChecked()
        draft.start_with_windows = self.autostart_switch.isChecked()
        draft.minimize_to_tray = self.tray_switch.isChecked()
        draft.dictation_mode = self.api_mode_combo.currentData() or "auto"
        draft.api_provider = self.api_provider_combo.currentData() or "deepseek"
        if draft.api_provider == "custom":
            draft.api_model = self.api_model_combo.currentText().strip()
        else:
            draft.api_model = str(self.api_model_combo.currentData() or "").strip()
        draft.api_base_url = self.api_base_edit.text().strip()
        draft.api_fallback = self.api_fallback_switch.isChecked()
        draft.api_cleanup = self.api_cleanup_switch.isChecked()
        draft.api_chat_model = self.api_chat_edit.text().strip()
        return draft

    def _save(self) -> None:
        draft = self._build_draft()
        spec = api_stt.PROVIDERS.get(draft.api_provider)
        if spec is None:
            self.mark_save_failed("Bilinmeyen API sağlayıcısı.")
            return
        key = self.api_key_edit.text().strip()
        if draft.api_provider == "custom" and draft.dictation_mode != "local" and (not draft.api_base_url or not draft.api_model):
            self.mark_save_failed("Özel sağlayıcı için sunucu adresi ve model adı gerekli.")
            return
        if draft.dictation_mode == "api" and spec.needs_key and not key:
            self.mark_save_failed(f"{spec.label} için API anahtarı gerekli.")
            return
        if key != self._loaded_keys.get(draft.api_provider, ""):
            if not secret_store.set_api_key(draft.api_provider, key):
                self.mark_save_failed("API anahtarı güvenli kasaya yazılamadı (keyring kullanılamıyor).")
                return
            self._loaded_keys[draft.api_provider] = key
        self.save_requested.emit(draft)
        # Ana pencere kaydı başarıyla tamamlarsa apply_config çağırır; hata olursa mark_save_failed

    # ------------------------------------------------------------------ API alanları
    def _refresh_api_fields(self, pid: str, *, model: str | None = None, load_key: bool = False) -> None:
        spec = api_stt.PROVIDERS.get(pid)
        if spec is None:
            return
        self.api_model_combo.blockSignals(True)
        try:
            self.api_model_combo.clear()
            if spec.id == "custom":
                self.api_model_combo.setEditable(True)
                self.api_model_combo.setEditText(model or "")
                line_edit = self.api_model_combo.lineEdit()
                if line_edit is not None:
                    line_edit.setPlaceholderText("Model adı (zorunlu)")
            else:
                self.api_model_combo.setEditable(False)
                self.api_model_combo.addItem(f"Varsayılan — {spec.default_model}", "")
                for m in spec.models:
                    self.api_model_combo.addItem(m.id, m.id)
                    idx = self.api_model_combo.count() - 1
                    price = ""
                    if m.price_per_hour_usd is not None:
                        price = f" (${m.billed_price():g}/saat" + (", promosyonlu" if m.promo_price_per_hour_usd is not None else "") + ")"
                    tip = f"{m.id}{price}: {m.note}" if m.note else f"{m.id}{price}"
                    self.api_model_combo.setItemData(idx, tip, Qt.ItemDataRole.ToolTipRole)
                wanted = (model or "").strip()
                if wanted and self.api_model_combo.findData(wanted) < 0:
                    self.api_model_combo.addItem(wanted, wanted)
                self.api_model_combo.setCurrentIndex(max(0, self.api_model_combo.findData(wanted)))
        finally:
            self.api_model_combo.blockSignals(False)
        if load_key:
            key = secret_store.get_api_key(pid)
            self._loaded_keys[pid] = key
            self.api_key_edit.blockSignals(True)
            self.api_key_edit.setText(key)
            self.api_key_edit.blockSignals(False)
        self._update_api_info(pid)
        self._update_api_controls_state()

    def _update_api_info(self, pid: str) -> None:
        spec = api_stt.PROVIDERS.get(pid)
        if spec is None:
            self.api_info_label.setText("")
            return
        parts: list[str] = [spec.notes] if spec.notes else []
        if spec.default_model:
            parts.append(f"Varsayılan dikte modeli: {spec.default_model}.")
        chat_default = api_stt.CHAT_MODEL_DEFAULTS.get(spec.id, "")
        if chat_default:
            parts.append(f"Varsayılan düzeltme (sohbet) modeli: {chat_default}.")
        if spec.key_url:
            parts.append(f"API anahtarı: {spec.key_url}")
        self.api_info_label.setText(" ".join(parts))

    def _update_api_controls_state(self) -> None:
        pid = self.api_provider_combo.currentData() or "deepseek"
        mode = self.api_mode_combo.currentData() or "auto"
        self.oauth_btn.setVisible(pid == "openrouter")
        self.api_base_row.setVisible(pid == "custom")
        self.api_fallback_switch.setEnabled(mode == "auto")

    def _update_privacy_note(self, mode: str) -> None:
        if mode == "local":
            text = (
                "Gizlilik: Yalnızca yerel moddasınız. Ses kaydınız ve dikte metinleriniz bu bilgisayardan çıkmaz; "
                "konuşma tanıma (Whisper) ve temizleme (Qwen3 4B) tamamen bu makinede çalışır, internet veya hesap gerekmez."
            )
        elif mode == "api":
            pid = self.api_provider_combo.currentData() or self.cfg.api_provider
            spec = api_stt.PROVIDERS.get(pid)
            label = spec.label if spec else pid
            text = (
                f"Gizlilik: Yalnızca API modundasınız. Ses kaydınız dikte için {label} sunucusuna gönderilir; "
                "temizleme açıksa metin de aynı sağlayıcının sohbet modeline gönderilir. Yerel model kullanılmaz."
            )
        else:
            text = (
                "Gizlilik: Otomatik modda önce bu bilgisayardaki yerel model kullanılır; ses cihazdan çıkmaz. "
                "Yerel model yoksa/hazır değilse veya başarısız olursa yalnızca 'API'ye geç' ve 'API ile temizle' açıksa "
                "kayıt/metin seçtiğiniz sağlayıcıya gönderilir. Tamamen çevrimdışı kalmak için 'Yalnızca yerel' modunu seçin."
            )
        self.privacy_note_label.setText(text)

    def _on_api_mode_changed(self, *args) -> None:
        self._update_api_controls_state()
        self._update_privacy_note(self.api_mode_combo.currentData() or "auto")

    def _on_api_provider_changed(self, *args) -> None:
        pid = self.api_provider_combo.currentData() or "deepseek"
        self._refresh_api_fields(pid, model="", load_key=True)
        self._update_privacy_note(self.api_mode_combo.currentData() or "auto")
        self.api_status_label.setText("")
        self.api_status_label.setProperty("role", "muted")
        self._repolish(self.api_status_label)

    def _set_api_status(self, text: str, role: str = "muted") -> None:
        self.api_status_label.setText(text)
        self.api_status_label.setProperty("role", role)
        self._repolish(self.api_status_label)

    def _on_test_connection(self) -> None:
        if self._test_running:
            return
        draft = self._build_draft()
        key = self.api_key_edit.text().strip()
        spec = api_stt.PROVIDERS.get(draft.api_provider)
        if spec is None:
            self._set_api_status("Bilinmeyen sağlayıcı.", "danger")
            return
        if spec.needs_key and not key:
            self._set_api_status("Önce API anahtarını girin.", "danger")
            return
        if draft.api_provider == "custom" and (not draft.api_base_url or not draft.api_model):
            self._set_api_status("Özel sağlayıcı için sunucu adresi ve model adı gerekli.", "danger")
            return
        self._test_running = True
        self.test_btn.setEnabled(False)
        self._set_api_status("Bağlantı test ediliyor…", "muted")
        stt_cfg = api_stt.STTConfig(
            provider=draft.api_provider, api_key=key, model=draft.api_model,
            base_url=draft.api_base_url, language=draft.language,
        )

        def work() -> None:
            try:
                ok, msg, _ = api_stt.check_provider(stt_cfg)
            except Exception as exc:  # pragma: no cover
                ok, msg = False, f"Beklenmeyen hata: {exc}"
            self._api_signals.test_done.emit(bool(ok), str(msg))

        threading.Thread(target=work, name="api-test", daemon=True).start()

    def _on_test_done(self, ok: bool, message: str) -> None:
        self._test_running = False
        self.test_btn.setEnabled(True)
        self._set_api_status(("✓ " if ok else "✗ ") + message, "success" if ok else "danger")

    def _on_oauth_clicked(self) -> None:
        if self._oauth_running:
            return
        self._oauth_running = True
        self.oauth_btn.setEnabled(False)
        self._set_api_status("Tarayıcıda OpenRouter girişi bekleniyor… Girişi tamamlayınca bu pencereye dönün.", "muted")

        def work() -> None:
            try:
                result = OpenRouterOAuth().authorize()
            except OAuthError as exc:
                self._api_signals.oauth_done.emit(False, exc.message)
                return
            except Exception as exc:
                self._api_signals.oauth_done.emit(False, f"Beklenmeyen hata: {exc}")
                return
            if not secret_store.set_api_key("openrouter", result.api_key):
                self._api_signals.oauth_done.emit(False, "Anahtar alındı ancak güvenli kasaya yazılamadı.")
                return
            self._api_signals.oauth_done.emit(True, result.api_key)

        threading.Thread(target=work, name="openrouter-oauth", daemon=True).start()

    def _on_oauth_done(self, ok: bool, payload: str) -> None:
        self._oauth_running = False
        self.oauth_btn.setEnabled(True)
        if not ok:
            self._set_api_status("OpenRouter girişi tamamlanmadı: " + payload, "danger")
            return
        # Sağlayıcı OpenRouter olabilir; anahtarı alana yaz ve kaydedilecek değişiklik olarak işaretle.
        idx = self.api_provider_combo.findData("openrouter")
        if idx >= 0 and self.api_provider_combo.currentIndex() != idx:
            self.api_provider_combo.setCurrentIndex(idx)
        self._loaded_keys["openrouter"] = payload
        self.api_key_edit.blockSignals(True)
        self.api_key_edit.setText(payload)
        self.api_key_edit.blockSignals(False)
        self._set_api_status("✓ OpenRouter hesabı bağlandı; anahtar güvenli kasaya kaydedildi.", "success")
        self._set_dirty(True)

    def mark_save_failed(self, message: str) -> None:
        self.save_status.setText(f"Kaydedilemedi: {message}")
        self.save_status.setProperty("role", "danger")
        self._repolish(self.save_status)

    def mark_saved(self, cfg: AppConfig) -> None:
        self.apply_config(cfg)
        self.save_status.setText("Kaydedildi ✓")
        self.save_status.setProperty("role", "success")
        self._repolish(self.save_status)

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()
