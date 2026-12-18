import uuid
from datetime import date

from pydantic import BaseModel, Field


class DailyCount(BaseModel):
    date: date
    count: int


class TopDestination(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    views: int


class KeywordCount(BaseModel):
    keyword: str
    count: int


class RatingSummary(BaseModel):
    total: int
    average: float | None
    new_in_period: int


class AdminKpi(BaseModel):
    """Khusus Admin (Dashboard Pemerintah)."""

    destinations_by_status: dict[str, int] = Field(description="Tanpa wisata yang dihapus")
    deleted_destinations: int
    published_by_category: dict[str, int]
    users_by_role: dict[str, int]
    businesses_by_status: dict[str, int]
    favorites_total: int
    itineraries_total: int
    searches_per_day: list[DailyCount] = Field(description="Pencarian (halaman pertama saja)")
    top_keywords: list[KeywordCount]
    zero_result_keywords: list[KeywordCount] = Field(description="Kata kunci tanpa hasil: kandidat data baru")


class DashboardKpi(BaseModel):
    scope: str = Field(description="managed = wisata milik Pengelola; all = semua (Admin)")
    start: date
    end: date
    views_per_day: list[DailyCount] = Field(description="Kunjungan halaman detail wisata")
    top_destinations: list[TopDestination]
    visitors_per_day: list[DailyCount] = Field(description="Pengunjung masuk (input Pengelola)")
    ratings: RatingSummary
    admin: AdminKpi | None = None
