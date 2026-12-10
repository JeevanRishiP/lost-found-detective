"""Unit tests for local and GCS storage service safety and round-trip."""

import errno
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from google.api_core.exceptions import NotFound as GCSNotFound

from app.core.config import Settings
from app.core.errors import BadRequestError
from app.services.storage import GCSStorageService, LocalStorageService


async def test_local_storage_put_get_delete(tmp_path: Path) -> None:
    store = LocalStorageService(tmp_path)
    await store.put_bytes("items/test.webp", b"webp-bytes")
    assert await store.get_bytes("items/test.webp") == b"webp-bytes"
    await store.delete("items/test.webp")
    assert await store.get_bytes("items/test.webp") is None
    # Deleting non-existent key is a safe no-op
    await store.delete("items/test.webp")


async def test_local_storage_blocks_path_traversal(tmp_path: Path) -> None:
    base_dir = tmp_path / "store"
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    store = LocalStorageService(base_dir)
    (base_dir / "escape_link").symlink_to(outside_dir)

    with pytest.raises(BadRequestError):
        await store.put_bytes("../escape.webp", b"bad")
    with pytest.raises(BadRequestError):
        await store.put_bytes("items/../../escape.webp", b"bad")
    with pytest.raises(BadRequestError):
        await store.get_bytes("/etc/passwd")
    with pytest.raises(BadRequestError):
        await store.get_bytes("items\\..\\escape.webp")
    with pytest.raises(BadRequestError):
        await store.get_bytes("escape_link/secret.webp")


async def test_gcs_storage_service_with_mock_client() -> None:
    blob = MagicMock()
    blob.download_as_bytes.return_value = b"gcs-webp"
    bucket = MagicMock()
    bucket.blob.return_value = blob
    client = SimpleNamespace(bucket=MagicMock(return_value=bucket))

    gcs = GCSStorageService(bucket_name="my-bucket", client=client)
    await gcs.put_bytes("items/a.webp", b"gcs-webp", content_type="image/webp")
    blob.upload_from_string.assert_called_once_with(b"gcs-webp", content_type="image/webp")

    assert await gcs.get_bytes("items/a.webp") == b"gcs-webp"
    await gcs.delete("items/a.webp")
    blob.delete.assert_called_once()

    blob.download_as_bytes.side_effect = GCSNotFound("missing")
    blob.delete.side_effect = GCSNotFound("missing")
    assert await gcs.get_bytes("items/missing.webp") is None
    await gcs.delete("items/missing.webp")


async def test_local_storage_defaults_to_temp_on_vercel_or_unwritable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_fallback = (Path(tempfile.gettempdir()) / "lost-found-storage").resolve()

    monkeypatch.delenv("VERCEL", raising=False)
    default_store = LocalStorageService()
    assert default_store._base_dir == expected_fallback
    default_dir = Settings(ENV="dev").LOCAL_STORAGE_DIR
    assert default_dir == "/tmp/lost_found_storage"

    monkeypatch.setenv("VERCEL", "1")
    vercel_store = LocalStorageService(tmp_path / "ignored-on-vercel")
    assert vercel_store._base_dir == expected_fallback
    expected_vercel_dir = str(Path(tempfile.gettempdir()) / "lost-found-storage")
    vercel_dir = Settings(ENV="dev").LOCAL_STORAGE_DIR
    assert vercel_dir == expected_vercel_dir

    monkeypatch.delenv("VERCEL", raising=False)
    readonly_dir = tmp_path / "readonly"
    readonly_dir.mkdir()
    with patch("app.services.storage.os.access", return_value=False):
        unwritable_store = LocalStorageService(readonly_dir)
        assert unwritable_store._base_dir == expected_fallback

    with patch.object(
        Path,
        "mkdir",
        side_effect=[OSError(errno.EROFS, "Read-only file system"), None],
    ):
        rofs_store = LocalStorageService("/read-only/lost-found")
        assert rofs_store._base_dir == expected_fallback
