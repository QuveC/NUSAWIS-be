"""Bentuk data destinasi yang dikirim ke client."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.destination import CrowdLevel


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str


class DistrictOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


# ---------------- Keramaian ----------------


class CrowdInfo(BaseModel):
    level: CrowdLevel | None = Field(
        description="SEPI / SEDANG / RAMAI. null = belum ada data atau belum diperbarui > 6 jam"
    )
    updated_at: datetime | None = Field(description="Waktu terakhir data keramaian diperbarui")


class CrowdDetail(CrowdInfo):
    current_visitors: int | None = Field(description="Pengunjung saat ini (null jika tidak diketahui)")


def _crowd_snapshot(crowd: Any) -> Any:
    """Ubah baris crowd_status jadi data publik.

    SDD 7.3: data yang tidak diperbarui lebih dari 6 jam ditampilkan sebagai belum
    diperbarui -> level & current_visitors dikosongkan, updated_at tetap dikirim.
    Dict (dari cache) diteruskan apa adanya.
    """
    if isinstance(crowd, dict):
        return crowd
    if crowd is None:
        return {"level": None, "updated_at": None, "current_visitors": None}
    fresh = crowd.is_fresh()
    return {
        "level": crowd.level if fresh else None,
        "updated_at": crowd.updated_at,
        "current_visitors": crowd.current_visitors if fresh else None,
    }


# ---------------- Destinasi ----------------


class PhotoOut(BaseModel):
    """Satu foto dari kolom destinations.photos."""

    url: str
    caption: str | None = None


class DestinationListItem(BaseModel):
    """Satu baris di daftar / hasil pencarian. Data lengkap ada di endpoint detail."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    address: str
    category: CategoryOut
    district: DistrictOut
    price_min: int | None
    price_max: int | None
    avg_rating: float | None
    rating_count: int | None
    cover_photo_url: str | None = Field(description="Foto sampul. null = belum ada foto")
    crowd: CrowdInfo

    _crowd = field_validator("crowd", mode="before")(_crowd_snapshot)


class DestinationDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    description: str | None
    address: str
    lat: float | None
    lng: float | None
    contact: str | None
    open_hours: dict | None
    price_min: int | None
    price_max: int | None
    facilities: list[str] | None
    attributes: dict | None = Field(description="Atribut khusus kategori")
    capacity: int | None
    category: CategoryOut
    district: DistrictOut
    avg_rating: float | None
    rating_count: int | None
    quality_score: float = Field(description="Skor kualitas fuzzy 0-100 (SDD 7.4)")
    crowd: CrowdDetail
    photos: list[PhotoOut] = Field(description="Galeri foto; yang pertama = sampul")
    updated_at: datetime

    _crowd = field_validator("crowd", mode="before")(_crowd_snapshot)
