import time
from datetime import timedelta
from pathlib import Path

from app.edgar.cache import DiskCache


def test_cache_round_trip_and_checksum(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    artifact = cache.put("sec/demo.json", b'{"ok": true}', {"url": "https://example.test"})
    hit = cache.get("sec/demo.json", timedelta(hours=1))
    assert hit is not None
    payload, cached = hit
    assert payload == b'{"ok": true}'
    assert cached.cache_hit is True
    assert cached.sha256 == artifact.sha256


def test_cache_expires(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.put("sec/demo.json", b"abc")
    time.sleep(0.01)
    miss = cache.get("sec/demo.json", timedelta(milliseconds=1))
    assert miss is None


def test_cache_detects_corruption(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.put("sec/demo.json", b"abc")
    (tmp_path / "sec" / "demo.json").write_bytes(b"tampered")
    assert cache.get("sec/demo.json", timedelta(hours=1)) is None


def test_cache_writable(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    assert cache.writable() is True


def test_cache_invalidate_removes_entry(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.put("sec/demo.json", b"abc")
    cache.invalidate("sec/demo.json")
    assert cache.get("sec/demo.json", timedelta(hours=1)) is None
    cache.put("sec/filings/0000320193/a.htm", b"one")
    cache.put("sec/filings/0000320193/b.htm", b"two")
    cache.invalidate_prefix("sec/filings/0000320193")
    assert cache.read("sec/filings/0000320193/a.htm") is None
    assert cache.read("sec/filings/0000320193/b.htm") is None
