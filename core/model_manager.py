"""Yerel modellerin ilk çalıştırmada internetten indirilmesi (setup'ı küçük tutar).

- Whisper large-v3-turbo (CTranslate2) ~1,6 GB — dikte için zorunlu (yerel mod).
- Qwen3 4B Instruct ~8,0 GB — yerel temizleme için isteğe bağlı; yalnızca yeterli
  donanım varsa veya kullanıcı isterse indirilir. İndirilmezse API/kurallar kullanılır.

İndirme: HTTP Range ile kaldığı yerden devam, yeniden deneme, ilerleme geri bildirimi.
"""
from __future__ import annotations

import os
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

import requests

from .paths import CLEANER_MODEL_REPO, data_dir, models_dir

WHISPER_REPO = "deepdml/faster-whisper-large-v3-turbo-ct2"
HF_BASE = "https://huggingface.co"


@dataclass(frozen=True)
class ModelFile:
    path: str
    size: int | None = None          # biliniyorsa bayt; küçük dosyalarda None olabilir
    optional: bool = False


@dataclass(frozen=True)
class ModelPack:
    key: str
    label: str
    folder: str
    repo: str
    files: tuple[ModelFile, ...]
    approx_bytes: int
    description: str

    def file_url(self, f: ModelFile) -> str:
        return f"{HF_BASE}/{self.repo}/resolve/main/{f.path}"

    def target_dir(self, root: Path | None = None) -> Path:
        return (root or models_dir()) / self.folder

    def is_installed(self, root: Path | None = None) -> bool:
        base = self.target_dir(root)
        for f in self.files:
            if f.optional:
                continue
            p = base / f.path
            if not p.is_file():
                return False
            if f.size is not None and p.stat().st_size != f.size:
                return False
        return True


WHISPER_PACK = ModelPack(
    key="whisper",
    label="Whisper large-v3-turbo (yerel dikte)",
    folder="whisper-large-v3-turbo",
    repo=WHISPER_REPO,
    files=(
        ModelFile("config.json"),
        ModelFile("model.bin", 1617884929),
        ModelFile("preprocessor_config.json"),
        ModelFile("tokenizer.json"),
        ModelFile("vocabulary.json"),
    ),
    approx_bytes=1_625_000_000,
    description="Yerel dikte için Whisper large-v3-turbo (CTranslate2). GPU yoksa CPU'da çalışır.",
)

CLEANER_PACK = ModelPack(
    key="cleaner",
    label="Qwen3 4B Instruct (yerel temizleme)",
    folder="Qwen3-4B-Instruct-2507",
    repo=CLEANER_MODEL_REPO,
    files=(
        ModelFile("config.json"),
        ModelFile("generation_config.json"),
        ModelFile("merges.txt"),
        ModelFile("model-00001-of-00003.safetensors", 3957900840),
        ModelFile("model-00002-of-00003.safetensors", 3987450520),
        ModelFile("model-00003-of-00003.safetensors", 99630640),
        ModelFile("model.safetensors.index.json"),
        ModelFile("tokenizer.json"),
        ModelFile("tokenizer_config.json"),
        ModelFile("vocab.json"),
    ),
    approx_bytes=8_040_000_000,
    description="Yerel yapay zekâ ile temizleme/düzeltme (dolgu sözcükleri, noktalama, özel adlar). Yalnızca güçlü GPU/Apple Silicon'da önerilir.",
)

MODEL_PACKS: dict[str, ModelPack] = {"whisper": WHISPER_PACK, "cleaner": CLEANER_PACK}


class ModelDownloadError(Exception):
    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


ProgressFn = Callable[[int, int | None, str], None]  # (indirilen bayt, toplam bayt veya None, dosya adı)


def get_pack(key: str) -> ModelPack:
    pack = MODEL_PACKS.get(key)
    if pack is None:
        raise ModelDownloadError(f"Bilinmeyen model paketi: {key}", retryable=False)
    return pack


def required_bytes(keys: Iterable[str], root: Path | None = None) -> int:
    total = 0
    for key in keys:
        pack = get_pack(key)
        for f in pack.files:
            if f.optional:
                continue
            dest = pack.target_dir(root) / f.path
            if dest.is_file():
                if f.size is None or dest.stat().st_size == f.size:
                    continue
            total += f.size or 0
    return total


def ensure_free_space(needed_bytes: int, root: Path | None = None) -> None:
    target = root or models_dir()
    target.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(str(target)).free
    if free < needed_bytes + 200 * 1024 * 1024:  # 200 MB pay
        raise ModelDownloadError(
            f"Yeterli disk alanı yok: yaklaşık {needed_bytes / 1e9:.1f} GB gerekiyor, "
            f"boş alan {free / 1e9:.1f} GB. Gereksiz dosyaları silin veya API modunu kullanın.",
            retryable=False,
        )


def _download_once(
    url: str,
    dest: Path,
    *,
    expected_size: int | None,
    session: requests.Session,
    progress: ProgressFn | None,
    cancel_event: threading.Event | None,
    timeout: tuple[float, float] = (15.0, 120.0),
) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    existing = part.stat().st_size if part.is_file() else 0
    headers: dict[str, str] = {}
    if existing and expected_size and existing >= expected_size:
        part.unlink(missing_ok=True)
        existing = 0
    if existing:
        headers["Range"] = f"bytes={existing}-"
    with session.get(url, headers=headers, stream=True, timeout=timeout) as resp:
        if resp.status_code == 416 and existing:
            # sunucu aralığı reddetti; baştan indir
            part.unlink(missing_ok=True)
            return _download_once(url, dest, expected_size=expected_size, session=session, progress=progress, cancel_event=cancel_event, timeout=timeout)
        if resp.status_code not in (200, 206):
            raise ModelDownloadError(f"İndirme başarısız (HTTP {resp.status_code}): {dest.name}", retryable=resp.status_code >= 500 or resp.status_code == 429)
        if resp.status_code == 200 and existing:
            existing = 0  # sunucu Range'i yok saydı, baştan yaz
        total = expected_size
        if total is None:
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit():
                total = existing + int(cl) if resp.status_code == 206 else int(cl)
        mode = "ab" if existing and resp.status_code == 206 else "wb"
        written = existing
        last_report = 0.0
        with open(part, mode) as fh:
            for chunk in resp.iter_content(chunk_size=1024 * 512):
                if cancel_event is not None and cancel_event.is_set():
                    raise ModelDownloadError("İndirme iptal edildi.", retryable=False)
                if not chunk:
                    continue
                fh.write(chunk)
                written += len(chunk)
                now = time.monotonic()
                if progress and now - last_report >= 0.15:
                    last_report = now
                    progress(written, total, dest.name)
        if progress:
            progress(written, total, dest.name)
    actual = part.stat().st_size
    if expected_size is not None and actual != expected_size:
        raise ModelDownloadError(f"Dosya boyutu beklenenden farklı: {dest.name} ({actual}/{expected_size} bayt).", retryable=True)
    os.replace(part, dest)


def download_file(
    pack: ModelPack,
    mf: ModelFile,
    *,
    root: Path | None = None,
    session: requests.Session | None = None,
    progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
    retries: int = 4,
) -> Path:
    """Tek dosyayı indirir; varsa yarım .part dosyasından devam eder."""
    dest = pack.target_dir(root) / mf.path
    if dest.is_file() and (mf.size is None or dest.stat().st_size == mf.size):
        return dest
    if dest.is_file() and mf.size is not None:
        dest.unlink(missing_ok=True)
    url = pack.file_url(mf)
    sess = session or requests.Session()
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            _download_once(url, dest, expected_size=mf.size, session=sess, progress=progress, cancel_event=cancel_event)
            return dest
        except ModelDownloadError as exc:
            last_exc = exc
            if not exc.retryable or attempt >= retries:
                raise
        except requests.RequestException as exc:
            last_exc = exc
        if cancel_event is not None and cancel_event.is_set():
            raise ModelDownloadError("İndirme iptal edildi.", retryable=False)
        time.sleep(min(8.0, 1.2 * (attempt + 1)))
    raise ModelDownloadError(f"{mf.path} indirilemedi: {last_exc}")


def download_pack(
    key: str,
    *,
    root: Path | None = None,
    session: requests.Session | None = None,
    progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
) -> list[Path]:
    pack = get_pack(key)
    ensure_free_space(required_bytes([key], root), root)
    sess = session or requests.Session()
    done: list[Path] = []
    for mf in pack.files:
        if mf.optional:
            continue
        done.append(download_file(pack, mf, root=root, session=sess, progress=progress, cancel_event=cancel_event))
    if not pack.is_installed(root):
        raise ModelDownloadError(f"{pack.label} indirme sonrası doğrulanamadı.", retryable=False)
    return done


def download_models(
    keys: Iterable[str],
    *,
    root: Path | None = None,
    progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
    session: requests.Session | None = None,
) -> dict[str, bool]:
    """Birden çok paketi sırayla indirir. {paket: başarılı} döndürür."""
    results: dict[str, bool] = {}
    for key in keys:
        pack = get_pack(key)
        if pack.is_installed(root):
            results[key] = True
            continue
        try:
            download_pack(key, root=root, session=session, progress=progress, cancel_event=cancel_event)
            results[key] = True
        except ModelDownloadError:
            results[key] = False
            raise
    return results
