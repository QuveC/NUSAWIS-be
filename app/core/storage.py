"""Penyimpanan foto (SDD 3.1 object storage, 6.3 aturan foto).

- Jenis file dicek dari isi file (magic bytes), bukan dari nama atau Content-Type kiriman.
- Maksimal UPLOAD_MAX_BYTES (2 MB), hanya JPG / PNG / WebP.
- Nama file diacak (uuid4), jadi nama asli dari user tidak pernah dipakai.

Backend "local" menyimpan ke folder MEDIA_ROOT dan dilayani di /media. Untuk object storage
(S3 / MinIO / GCS), buat kelas baru dengan method `save` dan `delete` yang sama lalu pilih
lewat STORAGE_BACKEND; kode lain tidak perlu berubah.
"""

import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.core.errors import ValidationFailed

# (awalan file, ekstensi). WebP: "RIFF" + 4 byte ukuran + "WEBP".
_SIGNATURES = (
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
)


def sniff_image(data: bytes) -> str | None:
    """Ekstensi dari isi file, atau None kalau bukan JPG / PNG / WebP."""
    for magic, ext in _SIGNATURES:
        if data.startswith(magic):
            return ext
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def read_image(upload: UploadFile, field: str = "file") -> tuple[bytes, str]:
    """Baca & validasi upload. Return (isi, ekstensi). Salah -> 422 di `field`.

    Dibaca maksimal UPLOAD_MAX_BYTES + 1 byte, jadi file besar tidak dimuat utuh ke memori.
    """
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
        """Simpan file dengan nama acak. Return URL publiknya."""
        name = f"{uuid.uuid4().hex}.{ext}"
        target = self.root / folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"{self.base_url}/{folder}/{name}"

    def delete(self, url: str | None) -> None:
        """Hapus file milik storage ini. URL luar (mis. hasil scraping) diabaikan."""
        if not url or not url.startswith(self.base_url + "/"):
            return
        relative = url[len(self.base_url) + 1 :]
        target = (self.root / relative).resolve()
        if self.root.resolve() in target.parents and target.is_file():
            target.unlink()


def get_storage() -> LocalStorage:
    # Dibuat tiap panggilan supaya perubahan setting (mis. saat test) langsung berlaku.
    if settings.STORAGE_BACKEND != "local":
        raise RuntimeError(f"STORAGE_BACKEND {settings.STORAGE_BACKEND!r} belum didukung")
    return LocalStorage(settings.MEDIA_ROOT, settings.MEDIA_BASE_URL)
