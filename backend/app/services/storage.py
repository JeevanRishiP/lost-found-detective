"""Object storage adapters (Local filesystem for dev/test, Cloud Storage for prod)."""

import asyncio
import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Protocol

from google.api_core.exceptions import NotFound as GCSNotFound
from google.cloud.storage import Client as GCSClient

from app.core.errors import BadRequestError


class StorageService(Protocol):
    """Protocol for storing and streaming sanitized item images."""

    async def put_bytes(self, key: str, data: bytes, content_type: str = "image/webp") -> None: ...

    async def get_bytes(self, key: str) -> bytes | None: ...

    async def delete(self, key: str) -> bool: ...


def _resolve_local_storage_dir(base_dir: str | Path | None) -> Path:
    """Resolve a writable local storage directory, falling back to temp storage."""
    fallback_dir = Path(tempfile.gettempdir()) / "lost-found-storage"
    if base_dir is None or os.getenv("VERCEL"):
        fallback_dir.mkdir(parents=True, exist_ok=True)
        return fallback_dir.resolve()
    candidate = Path(base_dir)
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        if not os.access(candidate, os.W_OK):
            raise PermissionError(f"Storage directory is not writable: {candidate}")
        return candidate.resolve()
    except OSError:
        fallback_dir.mkdir(parents=True, exist_ok=True)
        return fallback_dir.resolve()


class LocalStorageService:
    """Local directory image store for dev/test without Cloud Storage."""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        self._base_dir = _resolve_local_storage_dir(base_dir)

    def _safe_path(self, key: str) -> Path:
        if not key or "\\" in key or "\x00" in key:
            raise BadRequestError("Invalid storage key.")
        posix = PurePosixPath(key)
        if posix.is_absolute() or ".." in posix.parts or not posix.parts:
            raise BadRequestError("Invalid storage key.")
        resolved = (self._base_dir / Path(*posix.parts)).resolve()
        if not resolved.is_relative_to(self._base_dir):
            raise BadRequestError("Invalid storage key.")
        return resolved

    async def put_bytes(self, key: str, data: bytes, content_type: str = "image/webp") -> None:
        _ = content_type
        target = self._safe_path(key)

        def _write() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        await asyncio.to_thread(_write)

    async def get_bytes(self, key: str) -> bytes | None:
        target = self._safe_path(key)

        def _read() -> bytes | None:
            if not target.is_file():
                return None
            return target.read_bytes()

        return await asyncio.to_thread(_read)

    async def delete(self, key: str) -> bool:
        target = self._safe_path(key)

        def _unlink() -> bool:
            if target.is_file():
                target.unlink()
                return True
            return False

        return await asyncio.to_thread(_unlink)


class GCSStorageService:
    """Google Cloud Storage adapter; streams bytes via FastAPI without signed URLs."""

    def __init__(self, bucket_name: str, client: GCSClient | None = None) -> None:
        self._client = client or GCSClient()
        self._bucket = self._client.bucket(bucket_name)

    async def put_bytes(self, key: str, data: bytes, content_type: str = "image/webp") -> None:
        def _upload() -> None:
            blob = self._bucket.blob(key)
            blob.upload_from_string(data, content_type=content_type)

        await asyncio.to_thread(_upload)

    async def get_bytes(self, key: str) -> bytes | None:
        def _download() -> bytes | None:
            blob = self._bucket.blob(key)
            try:
                return blob.download_as_bytes()
            except GCSNotFound:
                return None

        return await asyncio.to_thread(_download)

    async def delete(self, key: str) -> bool:
        def _delete() -> bool:
            blob = self._bucket.blob(key)
            try:
                blob.delete()
                return True
            except GCSNotFound:
                return False

        return await asyncio.to_thread(_delete)
