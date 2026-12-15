"""API ile dikte: DeepSeek ASR, OpenAI uyumlu sağlayıcılar (Groq, OpenAI, OpenRouter, özel).

Bu modül yalnızca bulut dikte katmanıdır; arayüzden bağımsızdır. Kayıt float32 mono
olarak alınır, 16 kHz 16-bit PCM WAV'a çevrilip sağlayıcıya gönderilir.

Fiyatlar 15 Aralık 2026'da resmî kaynaklardan derlenmiştir (docs/API_RESEARCH.md).
"""
from __future__ import annotations

import io
import time
import wave
from dataclasses import dataclass
from typing import Any

import numpy as np
import requests

TARGET_SAMPLE_RATE = 16000
RESEARCH_DATE = "2026-12-15"
APP_TITLE = "Dikte"


class STTError(Exception):
    """Kullanıcıya gösterilebilecek dikte API hatası."""

    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False, code: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.retryable = retryable
        self.code = code


@dataclass(frozen=True)
class ModelSpec:
    id: str
    price_per_hour_usd: float | None = None
    promo_price_per_hour_usd: float | None = None
    min_billed_seconds: float = 0.0
    supports_language_hint: bool = True
    note: str = ""

    def billed_price(self) -> float | None:
        return self.promo_price_per_hour_usd if self.promo_price_per_hour_usd is not None else self.price_per_hour_usd


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    kind: str                     # "deepseek" | "openai_compat"
    base_url: str
    default_model: str
    models: tuple[ModelSpec, ...] = ()
    max_audio_seconds: float = 120.0
    max_file_mb: float = 25.0
    needs_key: bool = True
    supports_oauth: bool = False
    key_url: str = ""
    docs_url: str = ""
    notes: str = ""

    def model(self, model_id: str | None = None) -> ModelSpec | None:
        wanted = (model_id or self.default_model or "").strip()
        for m in self.models:
            if m.id == wanted:
                return m
        return None

    def model_ids(self) -> list[str]:
        return [m.id for m in self.models]

    def endpoint(self, base_url: str | None = None) -> str:
        base = (base_url or self.base_url or "").strip().rstrip("/")
        if not base:
            raise STTError("Sunucu adresi boş.", code="config")
        if self.kind == "deepseek":
            if base.endswith("/v1/tools/asr"):
                return base
            if base.endswith("/v1"):
                return base + "/tools/asr"
            return base + "/v1/tools/asr"
        if base.endswith("/audio/transcriptions"):
            return base
        return base + "/audio/transcriptions"


PROVIDERS: dict[str, ProviderSpec] = {
    "deepseek": ProviderSpec(
        id="deepseek",
        label="DeepSeek ASR",
        kind="deepseek",
        base_url="https://api.deepseek.com",
        default_model="deepseek-asr",
        models=(
            ModelSpec(
                "deepseek-asr", 0.116, 0.058, 1.0, supports_language_hint=False,
                note="Türkçe dahil 21 dil otomatik algılanır; 120 sn / 8 MiB sınırı.",
            ),
        ),
        max_audio_seconds=120.0,
        max_file_mb=8.0,
        needs_key=True,
        supports_oauth=False,
        key_url="https://platform.deepseek.com/api_keys",
        docs_url="https://api-docs.deepseek.com/guides/asr",
        notes="DeepSeek API anahtarıyla çalışır; 13 Kasım 2026'da eklenen ASR uç noktası. %50 indirimli fiyat sınırlı sürelidir.",
    ),
    "groq": ProviderSpec(
        id="groq",
        label="Groq Whisper (en ucuz)",
        kind="openai_compat",
        base_url="https://api.groq.com/openai/v1",
        default_model="whisper-large-v3-turbo",
        models=(
            ModelSpec("whisper-large-v3-turbo", 0.04, None, 10.0, True, "En ucuz seçenek; her istek en az 10 sn ücretlendirilir."),
            ModelSpec("whisper-large-v3", 0.111, None, 10.0, True, "Daha yüksek doğruluk; İngilizceye çeviri de yapar."),
        ),
        max_audio_seconds=120.0,
        max_file_mb=25.0,
        needs_key=True,
        key_url="https://console.groq.com/keys",
        docs_url="https://console.groq.com/docs/speech-to-text",
        notes="OpenAI uyumlu uç nokta; saatte 0,04 $ ile en düşük maliyet.",
    ),
    "openai": ProviderSpec(
        id="openai",
        label="OpenAI",
        kind="openai_compat",
        base_url="https://api.openai.com/v1",
        default_model="gpt-transcribe",
        models=(
            ModelSpec("gpt-transcribe", 0.27, None, 0.0, True, "Önerilen güncel model. Eski whisper-1 / gpt-4o-mini-transcribe 26 Şubat 2027'de kapanıyor."),
        ),
        max_audio_seconds=120.0,
        max_file_mb=25.0,
        needs_key=True,
        key_url="https://platform.openai.com/api-keys",
        docs_url="https://developers.openai.com/api/docs/guides/transcription",
        notes="OpenAI API anahtarı gerekir. Güncel önerilen model gpt-transcribe'tır.",
    ),
    "openrouter": ProviderSpec(
        id="openrouter",
        label="OpenRouter (OAuth / çoklu model)",
        kind="openai_compat",
        base_url="https://openrouter.ai/api/v1",
        default_model="openai/whisper-large-v3-turbo",
        models=(
            ModelSpec("openai/whisper-large-v3-turbo", None, None, 0.0, True, "Whisper turbo; fiyat sağlayıcıya göre değişir."),
            ModelSpec("openai/whisper-large-v3", None, None, 0.0, True, "Whisper large v3."),
            ModelSpec("openai/gpt-transcribe", None, None, 0.0, True, "OpenAI GPT Transcribe."),
            ModelSpec("qwen/qwen3-asr-1.7b", None, None, 0.0, True, "Qwen3 ASR 1.7B; hızlı ve ucuz."),
            ModelSpec("mistralai/voxtral-mini-transcribe-3", None, None, 0.0, True, "Mistral Voxtral Mini Transcribe."),
        ),
        max_audio_seconds=120.0,
        max_file_mb=25.0,
        needs_key=True,
        supports_oauth=True,
        key_url="https://openrouter.ai/keys",
        docs_url="https://openrouter.ai/docs/guides/overview/multimodal/stt",
        notes="OAuth PKCE ile OpenRouter hesabıyla giriş yapılabilir veya API anahtarı girilebilir. Tek anahtarla birçok STT modeli kullanılır.",
    ),
    "custom": ProviderSpec(
        id="custom",
        label="Özel (OpenAI uyumlu)",
        kind="openai_compat",
        base_url="",
        default_model="",
        models=(),
        max_audio_seconds=120.0,
        max_file_mb=25.0,
        needs_key=False,
        key_url="",
        docs_url="",
        notes="OpenAI uyumlu /audio/transcriptions sunan herhangi bir sunucu (ör. kendi sunucunuz).",
    ),
}


def get_provider(provider_id: str) -> ProviderSpec:
    spec = PROVIDERS.get(provider_id)
    if spec is None:
        raise STTError(f"Bilinmeyen dikte sağlayıcısı: {provider_id}", code="config")
    return spec


@dataclass
class STTConfig:
    provider: str = "deepseek"
    api_key: str = ""
    model: str = ""
    base_url: str = ""
    language: str = "tr"          # "tr", "en" veya "auto"
    timeout: float = 120.0
    temperature: float | None = None  # OpenRouter gibi destekleyen sağlayıcılar için isteğe bağlı


@dataclass
class TranscriptionResult:
    text: str
    provider: str
    model: str
    audio_seconds: float
    latency_ms: int
    estimated_cost_usd: float | None = None
    list_cost_usd: float | None = None
    raw: dict[str, Any] | None = None


# --------------------------------------------------------------------------- ses hazırlama

def resample_to_16k(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Kaydı 16 kHz mono float32'ye çevirir. PyAV varsa yüksek kaliteli SWR kullanır."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    sr = int(sample_rate)
    if sr == TARGET_SAMPLE_RATE or arr.size == 0:
        return np.ascontiguousarray(arr, dtype=np.float32)
    pcm16 = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    buf.seek(0)
    try:
        from faster_whisper.audio import decode_audio

        out = decode_audio(buf, sampling_rate=TARGET_SAMPLE_RATE)
        return np.ascontiguousarray(out, dtype=np.float32)
    except Exception:
        # yedek: doğrusal interpolasyon (PyAV/faster-whisper yoksa)
        out_len = max(1, int(round(arr.size * TARGET_SAMPLE_RATE / sr)))
        x_old = np.arange(arr.size, dtype=np.float64)
        x_new = np.linspace(0, arr.size - 1, out_len, dtype=np.float64)
        return np.interp(x_new, x_old, arr).astype(np.float32)


def encode_wav_16k(audio: np.ndarray, sample_rate: int, *, max_seconds: float = 120.0) -> tuple[bytes, float]:
    """Float32 mono kaydı 16 kHz 16-bit PCM WAV baytlarına çevirir. (wav, süre) döndürür."""
    if audio is None or len(audio) == 0:
        raise STTError("Ses kaydı boş.", code="audio")
    duration = len(audio) / float(sample_rate or 1)
    if duration > max_seconds + 0.01:
        raise STTError(f"Kayıt çok uzun ({duration:.0f} sn). Bu sağlayıcı en fazla {max_seconds:.0f} saniye kabul eder.", code="too_long")
    pcm = resample_to_16k(audio, sample_rate)
    pcm16 = (np.clip(pcm, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(TARGET_SAMPLE_RATE)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue(), duration


# --------------------------------------------------------------------------- hata çevirisi

def _error_detail(resp: requests.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err)
        if err:
            return str(err)
        if isinstance(body.get("message"), str):
            return body["message"]
    except Exception:
        pass
    try:
        return (resp.text or "")[:300]
    except Exception:
        return ""


def _friendly_http_error(provider: ProviderSpec, status: int, detail: str) -> STTError:
    label = provider.label
    info = f" ({detail})" if detail else ""
    if status == 400:
        return STTError(f"{label}: ses dosyası kabul edilmedi{info}.", status=400, code="bad_audio")
    if status == 401:
        return STTError(f"{label}: API anahtarı geçersiz (401).", status=401, code="auth")
    if status == 402:
        return STTError(f"{label}: hesap bakiyesi yetersiz (402).", status=402, code="balance")
    if status == 403:
        return STTError(f"{label}: bu isteğe izin verilmiyor (403){info}.", status=403, code="forbidden")
    if status == 404:
        return STTError(f"{label}: uç nokta veya model bulunamadı (404){info}.", status=404, code="not_found")
    if status == 408:
        return STTError(f"{label}: yükleme zaman aşımına uğradı (408).", status=408, retryable=True, code="timeout")
    if status == 413:
        return STTError(f"{label}: ses dosyası boyut sınırını aştı (413).", status=413, code="too_large")
    if status == 429:
        return STTError(f"{label}: çok fazla istek veya kota doldu (429). Biraz bekleyip tekrar deneyin.", status=429, retryable=True, code="rate_limit")
    if status in (503, 504) or status >= 500:
        return STTError(f"{label}: sunucu geçici olarak yanıt veremedi ({status}). Tekrar deneyin.", status=status, retryable=True, code="server")
    return STTError(f"{label}: istek reddedildi ({status}){info}.", status=status, code="http")


def _fmt_number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


# --------------------------------------------------------------------------- ana çağrı

def transcribe_audio(
    audio: np.ndarray,
    sample_rate: int,
    config: STTConfig,
    *,
    session: requests.Session | None = None,
    timeout: tuple[float, float] | None = None,
) -> TranscriptionResult:
    """Kaydı seçilen API sağlayıcısına gönderip metni döndürür. Bloklayıcıdır; arka plan iş parçacığında çağırın."""
    spec = get_provider(config.provider)
    api_key = (config.api_key or "").strip()
    if spec.needs_key and not api_key:
        raise STTError(f"{spec.label} için API anahtarı girilmemiş.", code="no_key")
    model_id = (config.model or spec.default_model or "").strip()
    if not model_id and spec.id != "custom":
        raise STTError(f"{spec.label} için model adı boş.", code="config")
    if spec.id == "custom" and not model_id:
        raise STTError("Özel sağlayıcı için model adı gerekli.", code="config")
    mspec = spec.model(model_id)

    wav, duration = encode_wav_16k(audio, sample_rate, max_seconds=spec.max_audio_seconds)
    size_mb = len(wav) / (1024.0 * 1024.0)
    if size_mb > spec.max_file_mb + 1e-6:
        raise STTError(
            f"Ses dosyası {_fmt_number(size_mb)} MB; {spec.label} en fazla {_fmt_number(spec.max_file_mb)} MB kabul eder.",
            code="too_large",
        )

    url = spec.endpoint(config.base_url or None)
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if spec.id == "openrouter":
        headers["HTTP-Referer"] = "https://oztech.local/dikte"
        headers["X-Title"] = APP_TITLE

    files = {"file": ("dikte.wav", wav, "audio/wav")}
    data: dict[str, str] = {}
    if spec.kind == "deepseek":
        # DeepSeek: yalnızca file alanı; dil otomatik algılanır.
        pass
    else:
        data["model"] = model_id
        data["response_format"] = "json"
        lang = (config.language or "auto").strip().lower()
        if lang in ("tr", "en") and (mspec is None or mspec.supports_language_hint):
            data["language"] = lang
        if config.temperature is not None and spec.id == "openrouter":
            data["temperature"] = _fmt_number(float(config.temperature))

    effective_timeout = timeout or (10.0, float(config.timeout or 120.0))
    client = session or requests
    started = time.perf_counter()
    try:
        resp = client.post(url, headers=headers, files=files, data=data, timeout=effective_timeout)
    except requests.exceptions.Timeout as exc:
        raise STTError(f"{spec.label} zamanında yanıt vermedi. İnternetinizi kontrol edip tekrar deneyin.", retryable=True, code="timeout") from exc
    except requests.exceptions.ConnectionError as exc:
        raise STTError(f"{spec.label} sunucusuna bağlanılamadı. İnternet bağlantınızı kontrol edin.", retryable=True, code="network") from exc
    except requests.RequestException as exc:
        raise STTError(f"Dikte isteği gönderilemedi: {exc}", retryable=True, code="request") from exc
    latency_ms = int(round((time.perf_counter() - started) * 1000))
    if resp.status_code != 200:
        raise _friendly_http_error(spec, resp.status_code, _error_detail(resp))

    raw: dict[str, Any] | None = None
    try:
        body = resp.json()
        raw = body if isinstance(body, dict) else None
    except Exception:
        body = None
    if isinstance(body, dict):
        text = str(body.get("text") or "").strip()
    else:
        text = (resp.text or "").strip()

    # Maliyet tahmini
    est_cost: float | None = None
    list_cost: float | None = None
    if spec.id == "openrouter" and isinstance(raw, dict):
        usage = raw.get("usage")
        if isinstance(usage, dict) and usage.get("cost") is not None:
            try:
                est_cost = float(usage["cost"])
                list_cost = est_cost
            except Exception:
                pass
    if mspec is not None and mspec.price_per_hour_usd is not None:
        billed_seconds = max(duration, mspec.min_billed_seconds)
        list_cost = billed_seconds / 3600.0 * mspec.price_per_hour_usd
        billed_price = mspec.billed_price() or mspec.price_per_hour_usd
        est_cost = billed_seconds / 3600.0 * billed_price

    return TranscriptionResult(
        text=text,
        provider=spec.id,
        model=model_id,
        audio_seconds=round(duration, 2),
        latency_ms=latency_ms,
        estimated_cost_usd=round(est_cost, 6) if est_cost is not None else None,
        list_cost_usd=round(list_cost, 6) if list_cost is not None else None,
        raw=raw,
    )


def check_provider(config: STTConfig, *, sample_audio: np.ndarray | None = None, sample_rate: int = 16000, session: requests.Session | None = None) -> tuple[bool, str, TranscriptionResult | None]:
    """Anahtar/bağlantı testi. Mümkünse kısa bir konuşma örneği gönderin; yoksa 0,7 sn sessizlik denenir."""
    if sample_audio is None:
        sample_audio = np.zeros(int(sample_rate * 0.7), dtype=np.float32)
    try:
        result = transcribe_audio(sample_audio, sample_rate, config, session=session, timeout=(8.0, 45.0))
        return True, f"Bağlantı başarılı: {get_provider(config.provider).label} / {result.model}", result
    except STTError as exc:
        return False, exc.message, None
    except Exception as exc:  # pragma: no cover
        return False, f"Beklenmeyen hata: {exc}", None


# --------------------------------------------------------------------------- API ile metin düzeltme (dikte sonrası)

CHAT_MODEL_DEFAULTS = {
    "deepseek": "deepseek-chat",
    "openai": "gpt-4o-mini",
    "openrouter": "openai/gpt-4o-mini",
    "groq": "llama-3.1-8b-instant",
    "custom": "",
}

CORRECTION_PROMPT = (
    "Sen Türkçe bir dikte düzelticisisin. Verilen metindeki dolgu sözcüklerini ve tekrarları çıkar; "
    "noktalama, büyük harf ve bariz yazım hatalarını düzelt; anlamı, üslubu ve özel adları koru. "
    "Metni yanıtlama, özetleme, yeni bilgi ekleme. Yalnızca düzeltilmiş metni döndür."
)


def chat_endpoint(provider_id: str, base_url: str | None = None) -> str:
    spec = get_provider(provider_id)
    base = (base_url or spec.base_url or "").strip().rstrip("/")
    if not base:
        raise STTError("Sunucu adresi boş.", code="config")
    if base.endswith("/chat/completions"):
        return base
    if spec.kind == "deepseek" and not base.endswith("/v1"):
        base += "/v1"
    return base + "/chat/completions"


def correct_text_api(text: str, provider_id: str, api_key: str = "", *, model: str | None = None, base_url: str | None = None, timeout: float = 60.0, session: requests.Session | None = None) -> str:
    """Dikte metnini sağlayıcının sohbet modeliyle düzeltir. Hata durumunda STTError yükseltir."""
    src = (text or "").strip()
    if not src:
        return ""
    spec = get_provider(provider_id)
    api_key = (api_key or "").strip()
    if spec.needs_key and not api_key:
        raise STTError(f"{spec.label} için API anahtarı girilmemiş.", code="no_key")
    model_id = (model or CHAT_MODEL_DEFAULTS.get(provider_id, "") or "").strip()
    if not model_id:
        raise STTError("API düzeltme modeli tanımlı değil.", code="config")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model_id,
        "messages": [{"role": "system", "content": CORRECTION_PROMPT}, {"role": "user", "content": src}],
        "temperature": 0.1, "max_tokens": 700, "stream": False,
    }
    client = session or requests
    try:
        resp = client.post(chat_endpoint(provider_id, base_url), headers=headers, json=payload, timeout=(8.0, timeout))
    except requests.exceptions.RequestException as exc:
        raise STTError(f"{spec.label} düzeltme isteği gönderilemedi: {exc}", retryable=True, code="network") from exc
    if resp.status_code != 200:
        raise _friendly_http_error(spec, resp.status_code, _error_detail(resp))
    try:
        data = resp.json()
        out = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    except Exception as exc:
        raise STTError("API düzeltme yanıtı okunamadı.", code="bad_response") from exc
    if len(out) >= 2 and out[0] in "\"'“”‘’" and out[-1] in "\"'“”‘’":
        out = out[1:-1].strip()
    if not out or (len(src) >= 12 and (len(out) > len(src) * 1.8 + 60 or len(out) < len(src) * 0.4)):
        raise STTError("API düzeltme yanıtı beklenmedik; kural sonucu kullanılacak.", code="bad_response")
    return " ".join(out.split())
