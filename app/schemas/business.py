import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.config import settings
from app.models.business import BusinessStatus
from app.schemas.destination import CategoryOut
from app.schemas.text import CONTROL_CHARS, clean_multiline, clean_single_line

# SDD 6.2: validasi format telepon. Angka, boleh diawali +, boleh spasi / tanda -.
PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 \-]{6,28}$")


class BusinessCreate(BaseModel):
    """Form pendaftaran usaha."""

    name: str = Field(min_length=1, max_length=150, description="Nama usaha")
    category_id: int = Field(ge=1, le=32767, description="Salah satu dari 6 kategori")
    description: str | None = Field(default=None, max_length=settings.BUSINESS_DESCRIPTION_MAX_LENGTH)
    address: str | None = Field(default=None, max_length=500)
    contact: str | None = Field(default=None, max_length=30, description="Contoh: 0812-3456-7890")

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if CONTROL_CHARS.search(value) or re.search(r"[<>]", value):
            raise ValueError("Nama usaha mengandung karakter yang tidak diizinkan")
        cleaned = clean_single_line(value)
        if cleaned is None or len(cleaned) < 3:
            raise ValueError("Nama usaha minimal 3 karakter")
        return cleaned

    _clean_text = field_validator("description", "address")(clean_multiline)

    @field_validator("contact")
    @classmethod
    def _check_contact(cls, value: str | None) -> str | None:
        value = clean_single_line(value)
        if value is not None and not PHONE_PATTERN.match(value):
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
        description="Entri wisata yang ditautkan setelah disetujui (SDD D-07)"
    )
    created_at: datetime


# ---------------- Verifikasi (Pengelola / Admin) ----------------


class BusinessReview(BaseModel):
    """Keputusan verifikasi. Usaha yang sudah diputuskan tidak bisa diubah lagi."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["APPROVED", "REJECTED"]
    reject_reason: str | None = Field(
        default=None, max_length=500, description="Wajib (min. 5 karakter) kalau REJECTED"
    )
    destination_id: uuid.UUID | None = Field(
        default=None,
        description="Opsional, hanya untuk APPROVED: tautkan ke wisata yang sudah ada (SDD D-07)",
    )

    _reason = field_validator("reject_reason")(clean_multiline)

    @model_validator(mode="after")
    def _check_decision(self):
        if self.status == "REJECTED":
            if not self.reject_reason or len(self.reject_reason) < 5:
                raise ValueError("Alasan penolakan wajib diisi (minimal 5 karakter)")
            if self.destination_id is not None:
                raise ValueError("Usaha yang ditolak tidak bisa ditautkan ke wisata")
        elif self.reject_reason is not None:
            raise ValueError("Alasan penolakan hanya untuk status REJECTED")
        return self


class Person(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class BusinessOwner(Person):
    email: str


class BusinessReviewOut(BusinessOut):
    """Pengajuan usaha dilihat dari sisi Pengelola / Admin."""

    owner: BusinessOwner
    reviewer: Person | None = Field(description="Pengelola / Admin yang memutuskan")


# ---------------- Dashboard Usaha (Pelaku Usaha) ----------------


def _product_name(value: str | None) -> str | None:
    if value is None:
        return None
    if CONTROL_CHARS.search(value) or re.search(r"[<>]", value):
        raise ValueError("Nama produk mengandung karakter yang tidak diizinkan")
    cleaned = clean_single_line(value)
    if cleaned is None or len(cleaned) < 2:
        raise ValueError("Nama produk minimal 2 karakter")
    return cleaned


class BusinessProfileUpdate(BaseModel):
    """Profil usaha yang disetujui. Kirim hanya field yang diubah."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    category_id: int | None = Field(default=None, ge=1, le=32767)
    description: str | None = Field(default=None, max_length=settings.BUSINESS_DESCRIPTION_MAX_LENGTH)
    address: str | None = Field(default=None, max_length=500)
    contact: str | None = Field(default=None, max_length=30)

    _name = field_validator("name")(BusinessCreate._check_name.__func__)
    _clean_text = field_validator("description", "address")(clean_multiline)
    _contact = field_validator("contact")(BusinessCreate._check_contact.__func__)

    @field_validator("name", "category_id", mode="before")
    @classmethod
    def _not_null(cls, value):
        if value is None:
            raise ValueError("Tidak boleh kosong")
        return value


class ProductIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    price: int | None = Field(default=None, ge=0, le=2_147_483_647, description="Rupiah. Kosong = hubungi penjual")
    sort_order: int = Field(default=0, ge=0, le=1000)

    _name = field_validator("name")(_product_name)
    _description = field_validator("description")(clean_multiline)


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    price: int | None = Field(default=None, ge=0, le=2_147_483_647)
    sort_order: int | None = Field(default=None, ge=0, le=1000)

    _name = field_validator("name")(_product_name)
    _description = field_validator("description")(clean_multiline)

    @field_validator("name", "sort_order", mode="before")
    @classmethod
    def _not_null(cls, value):
        if value is None:
            raise ValueError("Tidak boleh kosong")
        return value


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    price: int | None
    photo_url: str | None
    sort_order: int
    created_at: datetime
    updated_at: datetime


class BusinessPhotoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    caption: str | None
    sort_order: int


class LinkedDestination(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    avg_rating: float | None
    rating_count: int | None
    quality_score: float
    views_30d: int = Field(description="Kunjungan halaman detail 30 hari terakhir")


class BusinessDashboard(BaseModel):
    business: BusinessOut
    product_count: int
    photo_count: int
    destination: LinkedDestination | None = Field(description="Wisata yang ditautkan Pengelola (SDD D-07)")
