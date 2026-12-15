"""Dikte geçmişinin kalıcı saklanması."""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any

from .paths import data_dir

log = logging.getLogger("dikte.storage")


def _atomic_write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class HistoryStore:
    """Son dikte kayıtları (en yeni başta)."""

    def __init__(self, path: Path | None = None, limit: int = 60) -> None:
        self.path = path or (data_dir() / "history.json")
        self.limit = limit
        self.items: list[dict[str, Any]] = []

    def load(self) -> list[dict[str, Any]]:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self.items = [x for x in data if isinstance(x, dict) and "text" in x][: self.limit]
            except Exception as exc:
                log.warning("Dikte geçmişi okunamadı: %s", exc)
                self.items = []
        return self.items

    def add(self, raw: str, text: str, corrected: bool = False, method: str = "off") -> dict[str, Any]:
        entry = {
            "id": uuid.uuid4().hex[:10],
            "ts": time.time(),
            "raw": raw,
            "text": text,
            "corrected": bool(corrected and raw != text),
            "method": str(method or "off"),
        }
        self.items.insert(0, entry)
        self.items = self.items[: self.limit]
        self.save()
        return entry

    def delete(self, entry_id: str) -> None:
        self.items = [x for x in self.items if x.get("id") != entry_id]
        self.save()

    def clear(self) -> None:
        self.items = []
        self.save()

    def save(self) -> None:
        try:
            _atomic_write(self.path, self.items)
        except Exception as exc:
            log.warning("Dikte geçmişi kaydedilemedi: %s", exc)
