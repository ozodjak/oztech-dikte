"""Yerel konuşma tanıma: faster-whisper large-v3-turbo (GPU varsa CUDA, yoksa CPU)."""
from __future__ import annotations

import io
import logging
import os
import site
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal

from .paths import MODEL_DIR

log = logging.getLogger("dikte.transcriber")

MODEL_REPO = "deepdml/faster-whisper-large-v3-turbo-ct2"
MODEL_LABEL = "Whisper large-v3-turbo"


def _add_cuda_dll_directories() -> None:
    """CTranslate2'nin Windows'ta cuBLAS/cuDNN DLL'lerini bulmasını sağlar."""
    if os.name != "nt":
        return
    dirs: list[str] = []
    # PyTorch tekerleği CUDA 12 cuBLAS + cuDNN 9 DLL'lerini torch/lib altında taşır.
    try:
        import torch

        torch_lib = Path(torch.__file__).parent / "lib"
        if torch_lib.is_dir():
            dirs.append(str(torch_lib))
    except Exception:
        pass
    # pip ile kurulmuş nvidia-* paketleri (varsa)
    roots: list[str] = []
    try:
        roots.extend(site.getsitepackages())
    except Exception:
        pass
    for root in dict.fromkeys(roots):
        nvidia = Path(root) / "nvidia"
        if not nvidia.is_dir():
            continue
        for sub in ("cublas", "cudnn", "cuda_runtime", "cuda_nvrtc"):
            bin_dir = nvidia / sub / "bin"
            if bin_dir.is_dir():
                dirs.append(str(bin_dir))
    for d in dirs:
        try:
            os.add_dll_directory(d)
        except OSError:
            pass
    if dirs:
        os.environ["PATH"] = os.pathsep.join(dirs + [os.environ.get("PATH", "")])
        log.info("CUDA DLL klasörleri eklendi: %s", len(dirs))


def cuda_available() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def build_initial_prompt(vocab: list[str]) -> str | None:
    if not vocab:
        return None
    joined = ", ".join(vocab[:60])
    return f"Türkçe konuşma. Özel adlar ve terimler şöyle yazılır: {joined}."


def _silence(seconds: float = 0.4, sr: int = 16000) -> np.ndarray:
    return np.zeros(int(seconds * sr), dtype=np.float32)


TARGET_SAMPLE_RATE = 16000


def resample_to_16k(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Mikrofon kaydını (ör. 48 kHz) Whisper'ın beklediği 16 kHz mono float32'ye çevirir.

    faster-whisper, numpy dizisi verildiğinde örnekleme hızını kendisi değiştirmez;
    diziyi her zaman 16 kHz kabul eder. 48 kHz kaydı doğrudan vermek sesi 3 kat
    yavaşlatır ve sessizlik filtresinin tüm kaydı atmasına yol açar.
    """
    if audio is None:
        return np.zeros(0, dtype=np.float32)
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if int(sample_rate) == TARGET_SAMPLE_RATE:
        return np.ascontiguousarray(arr, dtype=np.float32)
    if arr.size == 0:
        return arr
    # PyAV tabanlı decode_audio, yüksek kaliteli yeniden örnekleme (SWR) yapar.
    pcm16 = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())
    buf.seek(0)
    from faster_whisper.audio import decode_audio

    out = decode_audio(buf, sampling_rate=TARGET_SAMPLE_RATE)
    return np.ascontiguousarray(out, dtype=np.float32)


class WhisperEngine(QObject):
    ready = Signal(dict)
    failed = Signal(str)
    loading_progress = Signal(str)

    def __init__(self, model_dir: Path | str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._model_dir = Path(model_dir) if model_dir else MODEL_DIR
        self._model = None
        self._load_lock = threading.Lock()
        self._transcribe_lock = threading.Lock()
        self._started = False
        self._state = "idle"
        self._device = "unknown"
        self._error: str | None = None
        self._load_seconds: float | None = None

    # ------------------------------------------------------------------ durum
    @property
    def is_ready(self) -> bool:
        return self._model is not None

    @property
    def state(self) -> str:
        return self._state

    @property
    def device(self) -> str:
        return self._device

    @property
    def error(self) -> str | None:
        return self._error

    def status(self) -> dict[str, Any]:
        return {
            "state": self._state,
            "device": self._device,
            "error": self._error,
            "model": MODEL_LABEL,
            "load_seconds": self._load_seconds,
        }

    # ------------------------------------------------------------------ yükleme
    def start_loading(self) -> None:
        if self._started:
            return
        self._started = True
        threading.Thread(target=self._load, name="whisper-loader", daemon=True).start()

    def _model_source(self) -> tuple[str, dict[str, Any]]:
        if (self._model_dir / "model.bin").is_file() and (self._model_dir / "config.json").is_file():
            return str(self._model_dir), {}
        raise RuntimeError(
            f"Whisper modeli indirilmemiş: {self._model_dir}. İlk kurulumda yerel modeli indirin veya API modunu kullanın."
        )

    def _load(self) -> None:
        with self._load_lock:
            try:
                self._state = "loading"
                self.loading_progress.emit("Konuşma modeli yükleniyor…")
                started = time.perf_counter()
                _add_cuda_dll_directories()
                from faster_whisper import WhisperModel

                source, kwargs = self._model_source()
                attempts: list[tuple[str, str]] = []
                if cuda_available():
                    attempts += [("cuda", "float16"), ("cuda", "int8_float16")]
                attempts += [("cpu", "int8")]

                last_exc: Exception | None = None
                for device, compute_type in attempts:
                    try:
                        log.info("Whisper yükleniyor: %s / %s / %s", source, device, compute_type)
                        model = WhisperModel(source, device=device, compute_type=compute_type, **kwargs)
                        # Isınma turu: ilk gerçek diktede gecikme olmasın
                        segments, _ = model.transcribe(
                            _silence(), language="tr", beam_size=1, vad_filter=False, without_timestamps=True
                        )
                        list(segments)
                        label = "GPU" if device == "cuda" else "CPU"
                        gpu_name = ""
                        if device == "cuda":
                            try:
                                import torch

                                gpu_name = torch.cuda.get_device_name(0)
                            except Exception:
                                gpu_name = ""
                        self._device = f"{label} • {MODEL_LABEL}" + (f" ({gpu_name})" if gpu_name else "")
                        self._load_seconds = round(time.perf_counter() - started, 2)
                        self._error = None
                        self._state = "ready"
                        self._model = model  # is_ready yalnızca tüm alanlar hazır olunca True olsun
                        log.info("Whisper hazır: %s (%.2f sn)", self._device, self._load_seconds)
                        self.ready.emit(self.status())
                        return
                    except Exception as exc:
                        last_exc = exc
                        log.warning("Whisper '%s' (%s/%s) yüklenemedi: %s", source, device, compute_type, exc)
                self._state = "error"
                self._error = f"Konuşma modeli yüklenemedi: {last_exc}"
                self.failed.emit(self._error)
            except Exception as exc:  # pragma: no cover
                self._state = "error"
                self._error = f"Konuşma modeli yüklenemedi: {exc}"
                log.exception("Whisper yükleme hatası")
                self.failed.emit(self._error)

    def mark_unavailable(self, message: str) -> None:
        """Yerel model indirilmemişse/başlatılmayacaksa durumu 'error' olarak işaretler."""
        self._state = "error"
        self._error = message
        self._device = "unknown"

    # ------------------------------------------------------------------ bellekten çıkarma
    def unload(self) -> None:
        """Modeli bellekten/GPU'dan çıkarır. Sonraki start_loading() ile yeniden yüklenebilir."""
        with self._load_lock, self._transcribe_lock:
            self._model = None
            self._started = False
            self._state = "idle"
            self._device = "unknown"
            self._error = None
            self._load_seconds = None
        import gc

        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
        log.info("Whisper modeli bellekten çıkarıldı")

    # ------------------------------------------------------------------ çözümleme
    def transcribe(self, audio: np.ndarray, sample_rate: int = 16000, *, language: str = "tr", vocab: list[str] | None = None) -> str:
        """Kaydı metne çevirir. Bloklayıcıdır; arka plan iş parçacığında çağırın."""
        model = self._model
        if model is None:
            raise RuntimeError(self._error or "Konuşma modeli henüz hazır değil.")
        if audio is None or len(audio) == 0:
            return ""
        if len(audio) < int(sample_rate * 0.25):
            return ""
        if float(np.max(np.abs(audio))) < 5e-4:
            return ""
        # Model her zaman 16 kHz bekler; mikrofon kaydı genellikle 44.1/48 kHz gelir.
        audio = resample_to_16k(audio, int(sample_rate))
        if audio.size < int(TARGET_SAMPLE_RATE * 0.25):
            return ""
        lang = None if language in ("auto", "", None) else language
        prompt = build_initial_prompt(vocab or [])
        with self._transcribe_lock:
            segments, _info = model.transcribe(
                audio,
                language=lang,
                task="transcribe",
                beam_size=5,
                best_of=5,
                temperature=0.0,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 250, "speech_pad_ms": 180},
                condition_on_previous_text=False,
                without_timestamps=True,
                initial_prompt=prompt,
                no_speech_threshold=0.6,
                compression_ratio_threshold=2.4,
            )
            parts = [segment.text.strip() for segment in segments]
        text = " ".join(p for p in parts if p)
        text = " ".join(text.split())
        return text
