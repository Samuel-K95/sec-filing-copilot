import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.edgar.models import CachedArtifact


class DiskCache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _paths(self, key: str) -> tuple[Path, Path]:
        safe = key.replace("\\", "/").lstrip("/")
        data_path = self.root / safe
        meta_path = data_path.with_suffix(data_path.suffix + ".meta.json")
        return data_path, meta_path

    def get(self, key: str, ttl: timedelta) -> tuple[bytes, CachedArtifact] | None:
        data_path, meta_path = self._paths(key)
        if not data_path.exists() or not meta_path.exists():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            fetched_at = datetime.fromisoformat(meta["fetched_at"])
        except (OSError, KeyError, ValueError, json.JSONDecodeError):
            return None
        if datetime.now(UTC) - fetched_at > ttl:
            return None
        payload = data_path.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        if digest != meta.get("sha256"):
            return None
        artifact = CachedArtifact(
            key=key,
            path=str(data_path),
            sha256=digest,
            fetched_at=fetched_at,
            cache_hit=True,
            bytes=len(payload),
        )
        return payload, artifact

    def put(self, key: str, payload: bytes, extra: dict[str, Any] | None = None) -> CachedArtifact:
        data_path, meta_path = self._paths(key)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(payload).hexdigest()
        fetched_at = datetime.now(UTC)
        tmp_data = data_path.with_suffix(data_path.suffix + ".tmp")
        tmp_meta = meta_path.with_suffix(meta_path.suffix + ".tmp")
        tmp_data.write_bytes(payload)
        meta = {
            "key": key,
            "sha256": digest,
            "fetched_at": fetched_at.isoformat(),
            "bytes": len(payload),
            **(extra or {}),
        }
        tmp_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        os.replace(tmp_data, data_path)
        os.replace(tmp_meta, meta_path)
        return CachedArtifact(
            key=key,
            path=str(data_path),
            sha256=digest,
            fetched_at=fetched_at,
            cache_hit=False,
            bytes=len(payload),
        )

    def read(self, key: str) -> bytes | None:
        data_path, _ = self._paths(key)
        if not data_path.exists():
            return None
        return data_path.read_bytes()

    def invalidate(self, key: str) -> None:
        data_path, meta_path = self._paths(key)
        data_path.unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)

    def invalidate_prefix(self, prefix: str) -> None:
        safe = prefix.replace("\\", "/").lstrip("/")
        root = self.root / safe
        if root.is_file():
            self.invalidate(safe)
            return
        if not root.exists():
            return
        for path in root.rglob("*"):
            if path.is_file():
                path.unlink(missing_ok=True)

    def writable(self) -> bool:
        probe = self.root / ".write_probe"
        try:
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return True
        except OSError:
            return False
