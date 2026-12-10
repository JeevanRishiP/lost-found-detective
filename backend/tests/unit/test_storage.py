"""Unit tests for local storage service safety and round-trip."""

from pathlib import Path

import pytest

from app.core.errors import BadRequestError
from app.services.storage import LocalStorageService


async def test_local_storage_put_get_delete(tmp_path: Path) -> None:
    store = LocalStorageService(tmp_path)
    await store.put_bytes("items/test.webp", b"webp-bytes")
    assert await store.get_bytes("items/test.webp") == b"webp-bytes"
    await store.delete("items/test.webp")
    assert await store.get_bytes("items/test.webp") is None


async def test_local_storage_blocks_path_traversal(tmp_path: Path) -> None:
    store = LocalStorageService(tmp_path)
    with pytest.raises(BadRequestError):
        await store.put_bytes("../escape.webp", b"bad")
    with pytest.raises(BadRequestError):
        await store.get_bytes("/etc/passwd")
