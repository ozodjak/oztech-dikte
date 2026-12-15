"""Model indirme yöneticisi testleri: ilerleme, Range ile devam, boyut doğrulama, katalog."""
from __future__ import annotations

import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from core import model_manager as mm
from core.model_manager import (
    CLEANER_PACK,
    MODEL_PACKS,
    WHISPER_PACK,
    ModelDownloadError,
    ModelFile,
    ModelPack,
    download_file,
    required_bytes,
)


class RangeHandler(BaseHTTPRequestHandler):
    payload_by_name: dict[str, bytes] = {}
    seen_ranges: list[str] = []

    def log_message(self, fmt, *args):
        return

    def do_GET(self):  # noqa: N802
        name = self.path.rsplit("/", 1)[-1]
        data = self.__class__.payload_by_name.get(name)
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        rng = self.headers.get("Range")
        if rng:
            self.__class__.seen_ranges.append(rng)
            start = int(rng.split("=")[1].split("-")[0])
            part = data[start:]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            self.send_header("Content-Length", str(len(part)))
            self.end_headers()
            self.wfile.write(part)
        else:
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


class ModelManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = os.urandom(1_200_000)
        RangeHandler.payload_by_name = {"a.bin": self.data, "b.json": b'{"ok": true}'}
        RangeHandler.seen_ranges = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.patcher = mock.patch.object(mm, "HF_BASE", f"http://127.0.0.1:{self.port}")
        self.patcher.start()
        self.pack = ModelPack(
            key="test", label="Test", folder="test-model", repo="test/repo",
            files=(ModelFile("a.bin", len(self.data)), ModelFile("b.json", 12)), approx_bytes=len(self.data) + 12,
            description="Test paketi",
        )

    def tearDown(self):
        self.patcher.stop()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def test_catalog_and_installed_check(self):
        self.assertEqual(set(MODEL_PACKS), {"whisper", "cleaner"})
        self.assertIn("model.bin", [f.path for f in WHISPER_PACK.files])
        self.assertGreater(WHISPER_PACK.approx_bytes, 1_500_000_000)
        self.assertGreater(CLEANER_PACK.approx_bytes, 7_000_000_000)
        self.assertFalse(WHISPER_PACK.is_installed(self.root))
        for f in WHISPER_PACK.files:
            p = WHISPER_PACK.target_dir(self.root) / f.path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x" * (f.size if f.size is not None else 10))
        self.assertTrue(WHISPER_PACK.is_installed(self.root))
        # yanlış boyutlu büyük dosya kurulu sayılmaz
        (WHISPER_PACK.target_dir(self.root) / "model.bin").write_bytes(b"x" * 10)
        self.assertFalse(WHISPER_PACK.is_installed(self.root))
        self.assertGreater(required_bytes(["whisper"], self.root), 1_500_000_000)

    def test_download_fresh_with_progress(self):
        events: list[tuple[int, int | None, str]] = []
        p = download_file(self.pack, self.pack.files[0], root=self.root, progress=lambda d, t, n: events.append((d, t, n)))
        self.assertEqual(p.read_bytes(), self.data)
        self.assertFalse(p.with_name(p.name + ".part").exists())
        self.assertTrue(events)
        self.assertEqual(events[-1][0], len(self.data))
        self.assertEqual(events[-1][1], len(self.data))
        self.assertIn("a.bin", events[-1][2])

    def test_resume_from_part_with_range(self):
        dest = self.pack.target_dir(self.root) / "a.bin"
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name("a.bin.part")
        part.write_bytes(self.data[:500_000])
        p = download_file(self.pack, self.pack.files[0], root=self.root)
        self.assertEqual(p.read_bytes(), self.data)
        self.assertTrue(any(r.startswith("bytes=500000-") for r in RangeHandler.seen_ranges), RangeHandler.seen_ranges)
        self.assertFalse(part.exists())

    def test_size_mismatch_raises(self):
        bad = ModelFile("a.bin", len(self.data) + 10)
        with self.assertRaises(ModelDownloadError):
            download_file(self.pack, bad, root=self.root, retries=0)
        dest = self.pack.target_dir(self.root) / "a.bin"
        self.assertFalse(dest.exists())  # yarım/yanlış dosya nihai isme taşınmaz

    def test_skip_existing_file(self):
        dest = self.pack.target_dir(self.root) / "a.bin"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.data)
        RangeHandler.seen_ranges = []
        p = download_file(self.pack, self.pack.files[0], root=self.root)
        self.assertEqual(p, dest)
        self.assertEqual(RangeHandler.seen_ranges, [])  # yeniden indirilmedi

    def test_cancel_stops_download(self):
        ev = threading.Event()
        ev.set()
        with self.assertRaises(ModelDownloadError) as ctx:
            download_file(self.pack, self.pack.files[0], root=self.root, cancel_event=ev, retries=0)
        self.assertIn("iptal", ctx.exception.message.lower())

    def test_insufficient_disk_error(self):
        fake = mock.Mock()
        fake.free = 100
        with mock.patch.object(mm.shutil, "disk_usage", return_value=fake):
            with self.assertRaises(ModelDownloadError) as ctx:
                mm.ensure_free_space(10_000_000, self.root)
        self.assertFalse(ctx.exception.retryable)
        self.assertIn("disk", ctx.exception.message.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
