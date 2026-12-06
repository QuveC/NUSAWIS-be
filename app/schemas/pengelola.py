"""Bentuk data fitur Pengelola: input pengunjung, statistik, dashboard, update info wisata."""

import re
import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings
from app.models.destination import CrowdLevel, DataStatus
from app.models.operations import VisitType
from app.schemas.business import PHONE_PATTERN
from app.schemas.destination import CategoryOut, DestinationDetail, DistrictOut
from app.schemas.text import CONTROL_CHARS, clean_multiline, clean_single_line

MAX_INT = 2_147_483_647

# ---------------- Input pengunjung ----------------


class VisitorLogIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: VisitType = Field(description="IN = masuk, OUT = keluar")
    count: int = Field(ge=1, le=settings.VISITOR_MAX_PER_INPUT, description="Jumlah orang")


class CrowdNow(BaseModel):
    """Keadaan hari ini, dihitung dari log pengunjung sejak pukul 00:00 (WIB)."""

    current_visitors: int = Field(description="max(0, masuk - keluar) hari ini")
    today_in: int
    today_out: int
    capacity: int | None
    ratio: float | None = Field(description="current_visitors / capacity, null kalau kapasitas kosong")
    level: CrowdLevel | None = Field(description="null kalau kapasitas kosong")
    updated_at: datetime | None = Field(description="Input terakhir hari ini")


class VisitorLogResult(BaseModel):
    destination_id: uuid.UUID
    type: VisitType
    count: int
    recorded_at: datetime
    crowd: CrowdNow


class Recorder(BaseModel):
    id: uuid.UUID
    name: str


class VisitorLogOut(BaseModel):
    type: VisitType
    count: int
    recorded_at: datetime
    recorded_by: Recorder | None


class VisitorDay(BaseModel):
    date: date
    total_in: int
    total_out: int


class VisitorStats(BaseModel):
    destination_id: uuid.UUID
    start: date
    end: date
    total_in: int
    total_out: int
    days: list[VisitorDay]


# ---------------- Dashboard ----------------


class ManagedDestinationItem(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: DataStatus
    deleted_at: datetime | None = Field(None, description="Terisi kalau sudah dihapus Admin")
    category: CategoryOut
    district: DistrictOut
    crowd: CrowdNow


class ManagedDestinationDetail(DestinationDetail):
    """Detail wisata untuk Pengelola: termasuk yang belum PUBLISHED, dengan keramaian hari ini."""

    status: DataStatus
    deleted_at: datetime | None = None
    crowd_today: CrowdNow


class CrowdLevelCount(BaseModel):
    SEPI: int = 0
    SEDANG: int = 0
    RAMAI: int = 0
    unknown: int = Field(0, description="Kapasitas kosong")


class DashboardStats(BaseModel):
    scope: str = Field(description="managed = wisata yang dipegang Pengelola; all = semua (Admin)")
    destinations: int
    today_in: int
    today_out: int
    current_visitors: int
    crowd_levels: CrowdLevelCount
    businesses_pending: int = Field(description="Pengajuan usaha yang menunggu verifikasi")


# ---------------- Update info wisata ----------------


def check_name(value: str) -> str:
    if CONTROL_CHARS.search(value) or re.search(r"[<>]", value):
        raise ValueError("Nama mengandung karakter yang tidak diizinkan")
    cleaned = clean_single_line(value)
    if cleaned is None or len(cleaned) < 2:
        raise ValueError("Nama minimal 2 karakter")
    return cleaned


ADMIN_ONLY_FIELDS = frozenset({"name", "category_id", "district_id", "status", "attributes"})


class DestinationUpdate(BaseModel):
    """Pengelola: info operasional (SDD 6.1). Admin: juga nama, kategori, kecamatan, status,
    dan atribut khusus kategori. Kirim `null` untuk mengosongkan field opsional."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150, description="Admin")
    category_id: int | None = Field(default=None, ge=1, le=32767, description="Admin")
    district_id: int | None = Field(default=None, ge=1, le=32767, description="Admin")
    status: DataStatus | None = Field(default=None, description="Admin: DRAFT / VERIFIED / PUBLISHED")
    attributes: dict | None = Field(default=None, description="Admin: atribut khusus kategori")
    description: str | None = Field(default=None, max_length=5000)
    address: str | None = Field(default=None, min_length=3, max_length=500)
    contact: str | None = Field(default=None, max_length=30)
    open_hours: dict[str, str] | None = Field(
        default=None,
        description='Contoh: {"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}',
    )
    price_min: int | None = Field(default=None, ge=0, le=MAX_INT)
    price_max: int | None = Field(default=None, ge=0, le=MAX_INT)
    facilities: list[str] | None = Field(default=None, max_length=30)
    capacity: int | None = Field(default=None, ge=1, le=1_000_000, description="Kosong = keramaian tidak dihitung")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    _description = field_validator("description")(clean_multiline)

    @field_validator("name", "category_id", "district_id", "status", mode="before")
    @classmethod
    def _required_if_sent(cls, value):
        if value is None:
            raise ValueError("Tidak boleh kosong")
        return value

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        return check_name(value)

    @field_validator("attributes")
    @classmethod
    def _check_attributes(cls, value: dict | None) -> dict | None:
        if value is not None and len(str(value)) > 5000:
            raise ValueError("Atribut terlalu besar (maks. 5000 karakter)")
        return value

    @field_validator("address")
    @classmethod
    def _check_address(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Alamat tidak boleh kosong")
        if CONTROL_CHARS.search(value) or re.search(r"[<>]", value):
            raise ValueError("Alamat mengandung karakter yang tidak diizinkan")
        return clean_single_line(value)

    @field_validator("contact")
    @classmethod
    def _check_contact(cls, value: str | None) -> str | None:
        value = clean_single_line(value)
        if value is not None and not PHONE_PATTERN.match(value):
            raise ValueError("Kontak harus nomor telepon (angka, boleh diawali +, spasi, atau -)")
        return value

    @field_validator("open_hours")
    @classmethod
    def _check_open_hours(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        if len(value) > 14:
            raise ValueError("Maksimal 14 baris jam buka")
        cleaned = {}
        for key, hours in value.items():
            key, hours = clean_single_line(key), clean_single_line(hours)
            if not key or not hours or len(key) > 30 or len(hours) > 100:
                raise ValueError("Setiap baris jam buka butuh nama hari (maks. 30) dan jam (maks. 100 karakter)")
            if CONTROL_CHARS.search(key + hours) or re.search(r"[<>]", key + hours):
                raise ValueError("Jam buka mengandung karakter yang tidak diizinkan")
            cleaned[key.lower()] = hours
        return cleaned

    @field_validator("facilities")
    @classmethod
    def _check_facilities(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        for facility in value:
            facility = clean_single_line(facility)
            if not facility or len(facility) > 50 or re.search(r"[<>]", facility):
                raise ValueError("Nama fasilitas 1-50 karakter, tanpa < atau >")
            if facility not in cleaned:
                cleaned.append(facility)
        return cleaned
