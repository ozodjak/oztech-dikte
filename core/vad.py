"""Kayıtta gerçekten konuşma olup olmadığını göreli ses seviyesiyle anlar.

Sabit bir ses eşiği aygıttan aygıta değişir: sessiz bir odada mikrofonun kendi gürültüsü
-65 dBFS olabilir, gürültülü bir odada -40 dBFS. Bu yüzden karar kaydın kendi gürültü
tabanına göre verilir: kaydın en sakin %10'u ile en yüksek %10'u karşılaştırılır; konuşma,
gürültü tabanının en az 10 dB üstüne çıkıp toplamda en az 0,3 saniye sürmelidir.

Ayrıca Whisper'a sessizlik verildiğinde modelin uydurduğu bilinen kalıp cümleler
("Altyazı M.K.", "İzlediğiniz için teşekkürler" gibi) ikinci savunma olarak elenir.
"""
from __future__ import annotations

import math
import re
import unicodedata

import numpy as np

FRAME_SECONDS = 0.03
NOISE_MARGIN_DB = 10.0
ABSOLUTE_FLOOR_DB = -58.0
MIN_VOICED_SECONDS = 0.3

# Whisper'ın sessizliğe verdiği tipik uydurma kalıplar (yalnızca kısa kayıtlarda elenir).
_HALLUCINATION_PHRASES = {
    "altyazi mk", "altyazi m k", "altyazi", "altyazilar", "ceviri",
    "abone olmayi unutmayin", "kanalima abone olmayi unutmayin",
    "izlediginiz icin tesekkurler", "izlediginiz icin tesekkur ederim", "izlediginiz icin tesekkur ederiz",
    "thanks for watching", "thank you for watching", "thanks for watching!", "thank you for watching!",
    "please subscribe", "subscribe to my channel",
    "mbc masr", "amara org community",
}
_CREDIT_WORDS = {"ceviri", "ve", "altyazi", "altyazilar", "mk", "m", "k"}
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")


def to_db(value: float) -> float:
    return 20.0 * math.log10(value) if value > 0 else -120.0


def frame_levels(audio: np.ndarray, sample_rate: int, frame_seconds: float = FRAME_SECONDS) -> list[float]:
    """Sesin kısa kareler halinde RMS seviyelerini döndürür."""
    if audio is None or len(audio) == 0 or sample_rate <= 0:
        return []
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    step = max(1, int(sample_rate * frame_seconds))
    usable = (arr.size // step) * step
    if usable == 0:
        return []
    chunks = arr[:usable].reshape(-1, step)
    rms = np.sqrt(np.mean(np.square(chunks), axis=1))
    return [float(x) for x in rms]


def analyse_levels(rms_values: list[float], chunk_seconds: float = FRAME_SECONDS, margin_db: float = NOISE_MARGIN_DB) -> dict:
    """Kare RMS değerlerinden gürültü tabanı, konuşma tepe seviyesi ve sesli süre çıkarır."""
    if not rms_values:
        return {"noise_db": -120.0, "speech_db": -120.0, "dynamic_db": 0.0, "voiced_seconds": 0.0}
    ordered = sorted(rms_values)

    def pct(fraction: float) -> float:
        idx = min(len(ordered) - 1, max(0, int(len(ordered) * fraction)))
        return ordered[idx]

    noise = pct(0.10)
    loud = pct(0.90)
    noise_db, speech_db = to_db(noise), to_db(loud)
    gate_db = noise_db + margin_db
    voiced = sum(1 for v in rms_values if to_db(v) >= gate_db)
    return {
        "noise_db": noise_db,
        "speech_db": speech_db,
        "dynamic_db": speech_db - noise_db,
        "voiced_seconds": voiced * chunk_seconds,
    }


def is_silent(stats: dict, floor_db: float = ABSOLUTE_FLOOR_DB, margin_db: float = NOISE_MARGIN_DB, min_voiced: float = MIN_VOICED_SECONDS) -> bool:
    """Kayıt konuşma içermiyor mu? (göreli taban + mutlak taban + durgun gürültü denetimi)"""
    if stats["speech_db"] < floor_db:
        return True
    if stats["voiced_seconds"] < min_voiced:
        return True
    # Tabanın çok yakınında ve hiç dalgalanma yoksa bu bir uğultu/cızırtıdır, konuşma değildir.
    if stats["speech_db"] < floor_db + 12.0 and stats["dynamic_db"] < margin_db * 0.6:
        return True
    return False


def has_speech(audio: np.ndarray, sample_rate: int) -> tuple[bool, dict]:
    """Kaydı inceler; (konuşma var mı, istatistikler) döndürür."""
    if audio is None or len(audio) < int(sample_rate * 0.25):
        return False, {"noise_db": -120.0, "speech_db": -120.0, "dynamic_db": 0.0, "voiced_seconds": 0.0}
    levels = frame_levels(audio, sample_rate)
    stats = analyse_levels(levels)
    return (not is_silent(stats)), stats


def trim_leading_silence(audio: np.ndarray, sample_rate: int, *, keep_seconds: float = 0.3) -> np.ndarray:
    """Kaydın başındaki uzun sessizliği kırpar (konuşma başlamadan önce en az keep_seconds bırakır).

    Whisper (özellikle whisper-large-v3-turbo) baştaki sessizliğe "Altyazı M.K." gibi
    jenerik altyazı kalıpları uydurabiliyor; sessizliği azaltmak bu uydurmayı da azaltır.
    """
    if audio is None or len(audio) == 0:
        return audio
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    sr = int(sample_rate or 0)
    if sr <= 0:
        return arr
    step = max(1, int(sr * FRAME_SECONDS))
    if arr.size < step * 6:
        return arr
    usable = (arr.size // step) * step
    frames = arr[:usable].reshape(-1, step)
    rms = np.sqrt(np.mean(np.square(frames), axis=1))
    stats = analyse_levels([float(x) for x in rms])
    gate_db = max(stats["noise_db"] + NOISE_MARGIN_DB, -55.0)
    onset: int | None = None
    run = 0
    for i, value in enumerate(rms):
        if to_db(float(value)) >= gate_db:
            run += 1
            if run >= 3:  # ~90 ms kesintisiz ses: tık/nefes değil, konuşma başlangıcı
                onset = i - 2
                break
        else:
            run = 0
    if onset is None:
        return arr
    keep_frames = max(1, int(round(keep_seconds / FRAME_SECONDS)))
    cut_frames = onset - keep_frames
    if cut_frames <= 0 or cut_frames * step < int(sr * 0.15):
        return arr
    return np.ascontiguousarray(arr[cut_frames * step:])


_PREFIX_HALLUCINATION_PATTERNS = (
    # "Altyazı M.K.", "Altyazı: M. K.", "Çeviri ve Altyazı M.K."
    re.compile(r"^\s*(?:çeviri\s+ve\s+)?altyazı\s*:?\s*m\.?\s*k\.?\s*[!.,:;…\-–—]*\s*", re.IGNORECASE),
    # "İzlediğiniz için teşekkürler"
    re.compile(r"^\s*[İi]zlediğiniz\s+için\s+teşekkür(?:ler| ederim| ederiz)?\s*[!.,]*\s*"),
    # "Abone olmayı unutmayın"
    re.compile(r"^\s*[Aa]bone\s+olmayı\s+unutmayın\s*[!.,]*\s*"),
)


def strip_hallucination_prefix(text: str) -> str:
    """Uzun kayıtların başında oluşabilen jenerik Whisper uydurmalarını temizler.

    Örn. "Altyazı M.K. Hıh! Yapay zeka..." → "Hıh! Yapay zeka..." (gerçek konuşma korunur).
    """
    out = " ".join((text or "").split())
    for _ in range(4):
        before = out
        for pat in _PREFIX_HALLUCINATION_PATTERNS:
            out = pat.sub("", out, count=1).strip()
        if out == before:
            break
    return out


def _normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKD", (text or "").lower())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    folded = folded.replace("ı", "i").replace("ş", "s").replace("ğ", "g").replace("ç", "c").replace("ö", "o").replace("ü", "u")
    folded = _PUNCT_RE.sub("", folded)
    return _SPACE_RE.sub(" ", folded).strip()


def looks_like_hallucination(text: str, duration_seconds: float, max_duration: float = 6.0) -> bool:
    """Kısa bir kayıtta modelin sessizlikten uydurduğu kalıp cümle mi?"""
    if duration_seconds > max_duration:
        return False
    norm = _normalise(text)
    if not norm:
        return True
    if norm in _HALLUCINATION_PHRASES:
        return True
    words = norm.split()
    # "Altyazı M.K.", "Çeviri ve Altyazı M.K." gibi jenerik satırları yakala
    if set(words) <= _CREDIT_WORDS and {"altyazi", "altyazilar"} & set(words):
        if "mk" in words or "m k" in norm:
            return True
    # Aynı kalıbın tekrar tekrar yazılması ("Altyazı M.K. Altyazı M.K.")
    for phrase in _HALLUCINATION_PHRASES:
        parts = phrase.split()
        if len(parts) >= 2 and words and len(words) % len(parts) == 0:
            if " ".join(words) == " ".join(parts * (len(words) // len(parts))):
                return True
    return False
