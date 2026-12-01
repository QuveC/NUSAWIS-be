import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.core.config import settings


class RatingIn(BaseModel):
    score: int = Field(ge=1, le=5, description="Bintang 1-5")
    comment: str | None = Field(
        default=None,
        max_length=settings.RATING_COMMENT_MAX_LENGTH,
        description="Ulasan (opsional). Kosong / spasi saja = tanpa ulasan.",
    )

    @field_validator("comment")
    @classmethod
    def _clean_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        # Rapikan spasi di awal/akhir & baris kosong berlebih, tapi pertahankan baris baru.
        lines = [" ".join(line.split()) for line in value.strip().splitlines()]
        cleaned = "\n".join(lines)
        while "\n\n\n" in cleaned:
            cleaned = cleaned.replace("\n\n\n", "\n\n")
        return cleaned or None


class MyRating(BaseModel):
    score: int
    comment: str | None
    created_at: datetime


class RatingSummary(BaseModel):
    avg_rating: float = Field(description="Rata-rata bintang destinasi (0 kalau belum ada rating)")
    rating_count: int


class MyRatingStatus(RatingSummary):
    destination_id: uuid.UUID
    my_rating: MyRating | None = Field(description="null = saya belum memberi rating")


class ReviewOut(BaseModel):
    id: uuid.UUID
    user_name: str
    score: int
    comment: str | None
    created_at: datetime


class ReviewPage(BaseModel):
    items: list[ReviewOut] = Field(description="Urut dari yang terbaru")
    total: int | None = Field(
        description="Jumlah seluruh ulasan. Hanya dihitung di halaman pertama (tanpa cursor)."
    )
    limit: int
    has_more: bool
    next_cursor: str | None = Field(description="Kirim sebagai ?cursor= untuk halaman berikutnya")
    locked: bool = Field(
        default=False, description="Tamu: true kalau masih ada ulasan lain (login untuk melihat)"
    )
