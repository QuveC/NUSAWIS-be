import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings
from app.models.business import BusinessStatus
from app.schemas.home import CategoryOut

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # kecuali tab & baris baru
_PHONE = re.compile(r"^\+?[0-9][0-9 \-]{6,28}$")


def _single_line(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


def _multi_line(value: str | None) -> str | None:
    """Rapikan spasi per baris, ringkas baris kosong berlebih, pertahankan baris baru."""
    if value is None:
        return None
    if _CONTROL_CHARS.search(value):
        raise ValueError("mengandung karakter yang tidak diizinkan")
    lines = [" ".join(line.split()) for line in value.strip().splitlines()]
    cleaned = "\n".join(lines)
    while "\n\n\n" in cleaned:
        cleaned = cleaned.replace("\n\n\n", "\n\n")
    return cleaned or None


class BusinessCreate(BaseModel):
    """Form pendaftaran usaha."""

    name: str = Field(min_length=1, max_length=150, description="Nama usaha")
    category_id: int = Field(
        ge=1, le=32767, description="Kategori usaha (pilihan dari `GET /home/categories`)"
    )
    description: str | None = Field(
        default=None, max_length=settings.BUSINESS_DESCRIPTION_MAX_LENGTH
    )
    address: str | None = Field(default=None, max_length=500)
    contact: str | None = Field(
        default=None, max_length=30, description="Nomor telepon / WhatsApp, contoh 0812-3456-7890"
    )

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        if _CONTROL_CHARS.search(value) or re.search(r"[<>]", value):
            raise ValueError("Nama usaha mengandung karakter yang tidak diizinkan")
        cleaned = _single_line(value)
        if cleaned is None or len(cleaned) < 3:
            raise ValueError("Nama usaha minimal 3 karakter")
        return cleaned

    @field_validator("description", "address")
    @classmethod
    def _clean_text(cls, value: str | None) -> str | None:
        return _multi_line(value)

    @field_validator("contact")
    @classmethod
    def _clean_contact(cls, value: str | None) -> str | None:
        value = _single_line(value)
        if value is not None and not _PHONE.match(value):
            raise ValueError("Kontak harus nomor telepon (angka, boleh diawali +, spasi, atau -)")
        return value


class BusinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    category: CategoryOut
    description: str | None
    address: str | None
    contact: str | None
    status: BusinessStatus = Field(description="PENDING / APPROVED / REJECTED")
    reject_reason: str | None = Field(description="Alasan penolakan (hanya kalau REJECTED)")
    reviewed_at: datetime | None = Field(description="Waktu diverifikasi Pengelola")
    destination_id: uuid.UUID | None = Field(
        description="Entri wisata yang ditautkan setelah disetujui (null kalau belum)"
    )
    created_at: datetime


class MyBusinesses(BaseModel):
    can_apply: bool = Field(
        description="true = boleh mengisi form pendaftaran (tidak punya usaha PENDING/APPROVED)"
    )
    items: list[BusinessOut] = Field(description="Semua pengajuan saya, terbaru dulu")
