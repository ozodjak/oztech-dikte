"""Mikrofon kaydı: sounddevice/PortAudio + basit enerji tabanlı sessizlik algılama."""
from __future__ import annotations

import logging
import math
import threading
from typing import Any

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

log = logging.getLogger("dikte.audio")

FRAME_SECONDS = 0.03
MAX_RECORD_SECONDS = 120.0
NO_SPEECH_TIMEOUT_SECONDS = 30.0

_HOST_PREFERENCE = {"Windows WASAPI": 0, "Windows WDM-KS": 1, "Windows DirectSound": 2, "MME": 3}
_SKIP_NAMES = ("ses eşleştiricisi", "sound mapper", "birincil ses yakalama", "primary sound capture")


def list_input_devices() -> list[dict[str, Any]]:
    """Kullanıcıya gösterilecek benzersiz mikrofon listesi (aynı ad için WASAPI tercih edilir)."""
    try:
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
    except Exception as exc:
        log.warning("Ses aygıtları listelenemedi: %s", exc)
        return []
    best: dict[str, dict[str, Any]] = {}
    for idx, dev in enumerate(devices):
        try:
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            name = str(dev.get("name", "")).strip()
            if not name or any(s in name.lower() for s in _SKIP_NAMES):
                continue
            host = str(hostapis[int(dev.get("hostapi", 0))].get("name", ""))
            score = _HOST_PREFERENCE.get(host, 9)
            entry = {
                "name": name,
                "index": idx,
                "samplerate": int(round(float(dev.get("default_samplerate", 48000) or 48000))),
                "hostapi": host,
                "score": score,
            }
            prev = best.get(name)
            if prev is None or score < prev["score"]:
                best[name] = entry
        except Exception:
            continue
    return sorted(best.values(), key=lambda d: (d["score"], d["name"].lower()))


def _default_input_name() -> str | None:
    try:
        default = sd.default.device
        idx = default[0] if isinstance(default, (list, tuple)) else default
        if idx is None or int(idx) < 0:
            return None
        return str(sd.query_devices(int(idx)).get("name", "")).strip()
    except Exception:
        return None


def resolve_input_device(name: str = "") -> dict[str, Any] | None:
    """Kayıt için aygıt seçer: kullanıcının seçimi → sistem varsayılanı → ilk aygıt."""
    devs = list_input_devices()
    if name:
        for d in devs:
            if d["name"] == name:
                return d
    default_name = _default_input_name()
    if default_name:
        for d in devs:
            if d["name"] == default_name:
                return d
    return devs[0] if devs else None


def _candidates_for(dev: dict[str, Any]) -> list[dict[str, Any]]:
    """Seçilen aygıt açılamazsa denenecek yedekler (aynı adın başka host API'si, sonra varsayılan)."""
    try:
        all_devs = sd.query_devices()
        hostapis = sd.query_hostapis()
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for idx, d in enumerate(all_devs):
        if int(d.get("max_input_channels", 0)) <= 0:
            continue
        if str(d.get("name", "")).strip() != dev["name"] or idx == dev["index"]:
            continue
        out.append(
            {
                "name": dev["name"],
                "index": idx,
                "samplerate": int(round(float(d.get("default_samplerate", 48000) or 48000))),
                "hostapi": str(hostapis[int(d.get("hostapi", 0))].get("name", "")),
            }
        )
    # MME yedekleri genelde en uyumludur; onları sona koy
    out.sort(key=lambda d: 0 if d["hostapi"] != "MME" else 1)
    return out


class AudioRecorder(QObject):
    """Kayıt + sessizlik algılama. Sinyaller ana iş parçacığına kuyruklanır."""

    level = Signal(float)                 # 0..1 arası görsel ses seviyesi
    speech_started = Signal()
    auto_stop_requested = Signal()
    no_speech_detected = Signal()
    finished = Signal(object, int)        # (float32 mono numpy dizisi, örnekleme hızı)
    cancelled = Signal()
    error = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._stream = None
        self._lock = threading.Lock()
        self._active = False
        self._cancel_requested = False
        self._frames: list[np.ndarray] = []
        self._sr = 48000
        self._block = 1440
        self._device_used: dict[str, Any] | None = None
        self._reset_vad_state()
        self._auto_stop = True
        self._silence_limit_frames = 53

    def _reset_vad_state(self) -> None:
        self._noise_floor: float | None = None
        self._calib_frames = 0
        self._voiced_run = 0
        self._speaking = False
        self._speech_frames = 0
        self._silence_frames = 0
        self._frame_count = 0
        self._idle_frames = 0
        self._stop_requested = False
        self._no_speech_sent = False
        self._max_frames = int(MAX_RECORD_SECONDS / FRAME_SECONDS)

    @property
    def is_recording(self) -> bool:
        return self._stream is not None

    @property
    def device_used(self) -> str:
        return (self._device_used or {}).get("name", "")

    # ------------------------------------------------------------------ başlat
    def start(self, device_name: str = "", *, auto_stop: bool = True, silence_seconds: float = 1.6) -> bool:
        if self._stream is not None:
            return True
        dev = resolve_input_device(device_name)
        if dev is None:
            self.error.emit("Kullanılabilir bir mikrofon bulunamadı. Ayarlar'dan mikrofon seçin.")
            return False

        candidates = [dev] + _candidates_for(dev)
        default_name = _default_input_name()
        if default_name:
            default_cands = [d for d in list_input_devices() if d["name"] == default_name and d["index"] not in {c["index"] for c in candidates}]
            candidates += default_cands

        last_error: Exception | None = None
        for cand in candidates:
            sr = max(8000, int(cand.get("samplerate") or 48000))
            block = max(1, int(round(sr * FRAME_SECONDS)))
            self._reset_vad_state()
            self._auto_stop = bool(auto_stop)
            self._silence_limit_frames = max(1, int(round(max(0.4, silence_seconds) / FRAME_SECONDS)))
            self._sr = sr
            self._block = block
            self._cancel_requested = False
            with self._lock:
                self._frames = []
            try:
                stream = sd.InputStream(
                    device=cand["index"],
                    samplerate=sr,
                    channels=1,
                    dtype="float32",
                    blocksize=block,
                    callback=self._callback,
                    finished_callback=self._on_stream_finished,
                )
                self._device_used = cand
                self._stream = stream
                self._active = True
                stream.start()
                log.info("Kayıt başladı: %s (%s, %d Hz)", cand["name"], cand.get("hostapi", "?"), sr)
                return True
            except Exception as exc:
                last_error = exc
                log.warning("Mikrofon açılamadı (%s / %s): %s", cand["name"], cand.get("hostapi"), exc)
                try:
                    stream.close()
                except Exception:
                    pass
                self._stream = None
                self._active = False
        self.error.emit(f"Mikrofon başlatılamadı: {last_error or 'bilinmeyen hata'}")
        return False

    # ------------------------------------------------------------------ callback (PortAudio iş parçacığı)
    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ARG002
        if not self._active or self._cancel_requested:
            return
        if status:
            log.debug("Ses akışı uyarısı: %s", status)
        try:
            mono = np.asarray(indata[:, 0], dtype=np.float32).copy()
        except Exception:
            return
        with self._lock:
            self._frames.append(mono)
        self._process_vad(mono)

    def _process_vad(self, mono: np.ndarray) -> None:
        if mono.size == 0:
            return
        rms = float(np.sqrt(np.mean(np.square(mono)) + 1e-12))
        # Görsel seviye: -58 dB .. -8 dB aralığını 0..1'e eşle
        db = 20.0 * math.log10(rms + 1e-7)
        level = max(0.0, min(1.0, (db + 58.0) / 48.0))
        self.level.emit(level)

        self._frame_count += 1
        if self._noise_floor is None:
            self._noise_floor = min(max(rms, 0.0005), 0.02)
        if self._calib_frames < 4:
            self._calib_frames += 1
            self._noise_floor = min(self._noise_floor, rms)
        # Eşikler kaydın kendi gürültü tabanına göre uyarlanır; düşük kazançlı mikrofonlarda
        # konuşma 0,012 RMS'in altında kalabildiği için mutlak taban olabildiğince düşük tutulur.
        start_thr = max(0.0045, self._noise_floor * 3.0 + 0.0008)
        cont_thr = max(0.0030, self._noise_floor * 2.0 + 0.0006)

        if not self._speaking:
            if rms > start_thr:
                self._voiced_run += 1
                # Tek bir tık/kapı sesi konuşma sayılmasın: en az 3 ardışık kare (~90 ms)
                if self._voiced_run >= 3:
                    self._speaking = True
                    self._speech_frames = self._voiced_run
                    self._silence_frames = 0
                    self._idle_frames = 0
                    self.speech_started.emit()
            else:
                self._voiced_run = 0
                self._noise_floor = 0.97 * self._noise_floor + 0.03 * min(rms, 0.015)
                if self._frame_count > 4:
                    self._idle_frames += 1
                    if not self._no_speech_sent and self._idle_frames * FRAME_SECONDS >= NO_SPEECH_TIMEOUT_SECONDS:
                        self._no_speech_sent = True
                        self.no_speech_detected.emit()
        else:
            if rms > cont_thr:
                self._silence_frames = 0
                self._speech_frames += 1
            else:
                self._silence_frames += 1
                # Kısa bir tık/ses patlaması konuşma sayılmasın: yeterli sesli kare yoksa sıfırla
                if self._speech_frames < 10 and self._silence_frames >= 25:
                    self._speaking = False
                    self._voiced_run = 0
                    self._speech_frames = 0
                    self._silence_frames = 0
                    return

        # Azami süre veya sessizlikte otomatik durdurma isteği
        if not self._stop_requested:
            too_long = self._frame_count >= self._max_frames
            silent_end = (
                self._auto_stop
                and self._speaking
                and self._speech_frames >= 10
                and self._silence_frames >= self._silence_limit_frames
            )
            if too_long or silent_end:
                self._stop_requested = True
                self.auto_stop_requested.emit()

    def _on_stream_finished(self) -> None:
        # PortAudio akışı kendiliğinden biterse (aygıt kaldırıldı vb.)
        if self._active and not self._cancel_requested:
            log.warning("Ses akışı beklenmedik şekilde sona erdi")
            self._active = False
            self.error.emit("Mikrofon bağlantısı kesildi. Kayıt durduruldu.")

    # ------------------------------------------------------------------ durdur / iptal
    def stop(self) -> None:
        """Kaydı bitirir ve elde edilen sesi `finished` sinyaliyle yayınlar."""
        self._finish(send=True)

    def cancel(self) -> None:
        """Kaydı iptal eder, sesi yok sayar."""
        self._finish(send=False)

    def _finish(self, *, send: bool) -> None:
        stream = self._stream
        if stream is None:
            return
        self._active = False
        self._cancel_requested = not send
        self._stream = None
        try:
            stream.stop()
        except Exception as exc:
            log.debug("Akış durdurulurken: %s", exc)
        try:
            stream.close()
        except Exception as exc:
            log.debug("Akış kapatılırken: %s", exc)
        with self._lock:
            frames = self._frames
            self._frames = []
        if not send:
            self.cancelled.emit()
            return
        if not frames:
            self.cancelled.emit()
            return
        audio = np.concatenate(frames).astype(np.float32, copy=False)
        if audio.size < int(self._sr * 0.25):
            self.cancelled.emit()
            return
        self.finished.emit(audio, int(self._sr))
