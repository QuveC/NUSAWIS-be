"""Bentuk data itinerary & budget (SDD 7.7, 8.2)."""

import re
import uuid
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from app.core.config import settings
from app.schemas.destination import CategoryOut, CrowdInfo, DistrictOut, _crowd_snapshot
from app.schemas.text import CONTROL_CHARS, clean_multiline, clean_single_line

MAX_COST = 100_000_000  # per orang per item
MAX_BUDGET = 1_000_000_000_000


def _clean_title(value: str | None) -> str | None:
    if value is None:
        return None
    if CONTROL_CHARS.search(value) or re.search(r"[<>]", value):
        raise ValueError("Judul mengandung karakter yang tidak diizinkan")
    cleaned = clean_single_line(value)
    if cleaned is None:
        raise ValueError("Judul wajib diisi")
    return cleaned


# ---------------- Request ----------------


class ItineraryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=150, examples=["Liburan akhir pekan"])
    start_date: date = Field(description="Tanggal mulai (tidak boleh sebelum hari ini)")
    end_date: date = Field(description="Tanggal selesai, >= start_date")
    num_people: int = Field(default=1, ge=1, le=settings.ITINERARY_MAX_PEOPLE)
    budget_limit: int | None = Field(
        default=None, ge=0, le=MAX_BUDGET, description="Batas budget total (Rp), opsional"
    )

    _title = field_validator("title")(_clean_title)

    @field_validator("end_date")
    @classmethod
    def _check_dates(cls, end_date: date, info: ValidationInfo) -> date:
        start_date = info.data.get("start_date")
        if start_date is not None:
            check_date_range(start_date, end_date)
        return end_date


class ItineraryUpdate(BaseModel):
    """Semua field opsional. Kirim `budget_limit: null` untuk menghapus batas budget."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=150)
    start_date: date | None = None
    end_date: date | None = None
    num_people: int | None = Field(default=None, ge=1, le=settings.ITINERARY_MAX_PEOPLE)
    budget_limit: int | None = Field(default=None, ge=0, le=MAX_BUDGET)

    _title = field_validator("title")(_clean_title)

    @field_validator("title", "start_date", "end_date", "num_people", mode="before")
    @classmethod
    def _not_null(cls, value):
        if value is None:
            raise ValueError("Tidak boleh kosong")
        return value


class ItineraryItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destination_id: uuid.UUID
    day_no: int = Field(ge=1, le=settings.ITINERARY_MAX_DAYS, description="Hari ke- (mulai 1)")
    start_time: time | None = Field(default=None, examples=["09:00"])
    end_time: time | None = Field(default=None, examples=["11:00"])
    est_cost: int | None = Field(
        default=None,
        ge=0,
        le=MAX_COST,
        description="Biaya per orang (Rp). Kosong = (price_min + price_max) / 2 destinasi",
    )
    note: str | None = Field(default=None, max_length=300)
    source: Literal["AUTO", "MANUAL"] = Field(
        default="MANUAL", description="AUTO = dari itinerary otomatis (bisa diacak ulang)"
    )
    reason: str | None = Field(default=None, max_length=200, description="Alasan dipilih (item AUTO)")

    _note = field_validator("note")(clean_multiline)
    _reason = field_validator("reason")(lambda v: clean_single_line(v))

    @field_validator("start_time", "end_time")
    @classmethod
    def _minutes_only(cls, value: time | None) -> time | None:
        return value.replace(second=0, microsecond=0, tzinfo=None) if value else value

    @model_validator(mode="after")
    def _check_times(self):
        if (self.start_time is None) != (self.end_time is None):
            raise ValueError("Jam mulai dan jam selesai harus diisi keduanya atau dikosongkan")
        if self.start_time is not None and self.start_time >= self.end_time:
            raise ValueError("Jam selesai harus setelah jam mulai")
        return self


class ItineraryItemsIn(BaseModel):
    """Seluruh jadwal (menggantikan jadwal lama). Urutan di list = urutan tampil per hari."""

    model_config = ConfigDict(extra="forbid")

    items: list[ItineraryItemIn] = Field(max_length=settings.ITINERARY_MAX_ITEMS)


class ItinerarySave(ItineraryCreate):
    """Data perjalanan + seluruh jadwal (PUT /itineraries/{id})."""

    start_date: date
    items: list[ItineraryItemIn] = Field(default_factory=list, max_length=settings.ITINERARY_MAX_ITEMS)


def check_date_range(start: date, end: date) -> None:
    if end < start:
        raise ValueError("Tanggal selesai tidak boleh sebelum tanggal mulai")
    if (end - start).days + 1 > settings.ITINERARY_MAX_DAYS:
        raise ValueError(f"Lama perjalanan maksimal {settings.ITINERARY_MAX_DAYS} hari")


# ---------------- Response ----------------

BudgetStatus = Literal["OK", "OVER"]
WarningCode = Literal["OUTSIDE_OPEN_HOURS", "CROWDED", "UNAVAILABLE"]


class ItemWarning(BaseModel):
    code: WarningCode
    message: str


class ItineraryDestination(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    category: CategoryOut
    district: DistrictOut
    price_min: int | None
    price_max: int | None
    open_hours: dict | None
    crowd: CrowdInfo

    _crowd = field_validator("crowd", mode="before")(_crowd_snapshot)


class ItineraryItemOut(BaseModel):
    id: uuid.UUID
    day_no: int
    date: date
    start_time: time | None
    end_time: time | None
    est_cost: int = Field(description="Biaya per orang (Rp)")
    note: str | None
    source: Literal["AUTO", "MANUAL"] = "MANUAL"
    reason: str | None = None
    destination: ItineraryDestination
    warnings: list[ItemWarning] = Field(description="Peringatan, bukan penolakan (SDD 7.7)")


class ItinerarySummary(BaseModel):
    id: uuid.UUID
    title: str
    start_date: date
    end_date: date
    num_days: int
    num_people: int
    budget_limit: int | None
    estimated_budget: int = Field(description="Total semua item x num_people (Rp)")
    budget_status: BudgetStatus | None = Field(description="null kalau budget_limit kosong")
    item_count: int
    created_at: datetime
    updated_at: datetime


class ItineraryDetail(ItinerarySummary):
    preferences: dict | None = Field(None, description="Preferensi itinerary otomatis: pace, category_ids, district_ids")
    items: list[ItineraryItemOut]


class BudgetDay(BaseModel):
    day_no: int
    date: date
    item_count: int
    per_person: int
    total: int


class ItineraryBudget(BaseModel):
    itinerary_id: uuid.UUID
    num_people: int
    budget_limit: int | None
    per_person: int = Field(description="Jumlah est_cost semua item")
    total: int = Field(description="per_person x num_people")
    status: BudgetStatus | None = Field(description="OK / OVER, null kalau budget_limit kosong")
    remaining: int | None = Field(description="budget_limit - total (negatif = lebih)")
    days: list[BudgetDay]


# ---------------- Itinerary otomatis ----------------

Pace = Literal["SANTAI", "SEDANG", "PADAT"]


class SmartPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pace: Pace = Field(default="SEDANG", description="Jadwal per hari: SANTAI 2, SEDANG 3, PADAT 4")
    category_ids: list[int] = Field(default_factory=list, max_length=10, description="Kategori yang disukai")
    district_ids: list[int] = Field(default_factory=list, max_length=20, description="Kecamatan yang disukai")


class ItineraryGenerate(SmartPreferences):
    """Buat itinerary otomatis dari budget, tanggal, dan preferensi."""

    title: str | None = Field(default=None, max_length=150, description="Kosong = dibuat otomatis")
    start_date: date
    end_date: date
    num_people: int = Field(default=1, ge=1, le=settings.ITINERARY_MAX_PEOPLE)
    budget_limit: int = Field(ge=0, le=MAX_BUDGET, description="Budget total semua orang (Rp)")
    seed: int | None = Field(default=None, description="Untuk hasil yang bisa diulang (test)")

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        return _clean_title(value) if value is not None and value.strip() else None

    @field_validator("end_date")
    @classmethod
    def _check_dates(cls, end_date: date, info: ValidationInfo) -> date:
        start_date = info.data.get("start_date")
        if start_date is not None:
            check_date_range(start_date, end_date)
        return end_date


class ItineraryRegenerate(BaseModel):
    """Acak ulang. Preferensi kosong = pakai preferensi terakhir itinerary ini."""

    model_config = ConfigDict(extra="forbid")

    pace: Pace | None = None
    category_ids: list[int] | None = Field(default=None, max_length=10)
    district_ids: list[int] | None = Field(default=None, max_length=20)
    keep_item_ids: list[uuid.UUID] = Field(default_factory=list, description="Jadwal AUTO yang tidak ikut diacak")
    keep_manual: bool = Field(default=True, description="Jadwal yang ditambahkan manual tetap dipertahankan")
    seed: int | None = None


class ItemReroll(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int | None = None


class SmartItineraryResult(ItineraryDetail):
    notes: list[str] = Field(default_factory=list, description="Catatan penyusunan, mis. budget kurang")
