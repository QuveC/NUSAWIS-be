import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.core.errors import ValidationFailed

_SIGNATURES = (
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
)


def sniff_image(data: bytes) -> str | None:
    for magic, ext in _SIGNATURES:
        if data.startswith(magic):
            return ext
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def read_image(upload: UploadFile, field: str = "file") -> tuple[bytes, str]:
    data = upload.file.read(settings.UPLOAD_MAX_BYTES + 1)
    if not data:
        raise ValidationFailed({field: "File kosong"})
    if len(data) > settings.UPLOAD_MAX_BYTES:
        raise ValidationFailed({field: f"Ukuran maksimal {settings.UPLOAD_MAX_BYTES // (1024 * 1024)} MB"})
    ext = sniff_image(data)
    if ext is None:
        raise ValidationFailed({field: "Hanya gambar JPG, PNG, atau WebP"})
    return data, ext


class LocalStorage:
    def __init__(self, root: str, base_url: str):
        self.root = Path(root)
        self.base_url = base_url.rstrip("/")

    def save(self, data: bytes, ext: str, folder: str) -> str:
        name = f"{uuid.uuid4().hex}.{ext}"
        target = self.root / folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"{self.base_url}/{folder}/{name}"

    def delete(self, url: str | None) -> None:
        if not url or not url.startswith(self.base_url + "/"):
            return
        relative = url[len(self.base_url) + 1 :]
        target = (self.root / relative).resolve()
        if self.root.resolve() in target.parents and target.is_file():
            target.unlink()


def get_storage() -> LocalStorage:
    if settings.STORAGE_BACKEND != "local":
        raise RuntimeError(f"STORAGE_BACKEND {settings.STORAGE_BACKEND!r} belum didukung")
    return LocalStorage(settings.MEDIA_ROOT, settings.MEDIA_BASE_URL)
