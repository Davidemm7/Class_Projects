"""Layer 8 (Integration): raw document (bronze) object storage.

Primary backend: MinIO/S3. Fallback: local filesystem. Used to persist the
immutable bronze copies of ingested documents.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.config import get_settings


class LocalObjectStore:
    def __init__(self, root: str, bucket: str) -> None:
        self.base = Path(root) / bucket
        self.base.mkdir(parents=True, exist_ok=True)

    def put(self, key: str, data: bytes) -> str:
        path = self.base / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return f"file://{path}"

    def get(self, key: str) -> bytes:
        return (self.base / key).read_bytes()

    def delete(self, key: str) -> None:
        p = self.base / key
        if p.exists():
            p.unlink()


class MinioObjectStore:  # pragma: no cover - needs running MinIO
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str) -> None:
        from minio import Minio  # lazy

        self.bucket = bucket
        self.client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=False)
        if not self.client.bucket_exists(bucket):
            self.client.make_bucket(bucket)

    def put(self, key: str, data: bytes) -> str:
        import io

        self.client.put_object(self.bucket, key, io.BytesIO(data), length=len(data))
        return f"s3://{self.bucket}/{key}"

    def get(self, key: str) -> bytes:
        return self.client.get_object(self.bucket, key).read()

    def delete(self, key: str) -> None:
        self.client.remove_object(self.bucket, key)


@lru_cache
def get_objectstore():
    s = get_settings()
    if s.objectstore_backend == "minio" and s.objectstore_endpoint:
        try:
            return MinioObjectStore(s.objectstore_endpoint, s.objectstore_access_key or "",
                                    s.objectstore_secret_key or "", s.objectstore_bucket)
        except Exception:
            pass
    return LocalObjectStore(s.objectstore_local_path, s.objectstore_bucket)
