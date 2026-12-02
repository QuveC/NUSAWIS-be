import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.schemas.text import clean_multiline


class RatingIn(BaseModel):
    score: int = Field(ge=1, le=5, description="Bintang 1-5")
    comment: str | None = Field(
        default=None,
        max_length=settings.RATING_COMMENT_MAX_LENGTH,
        description="Ulasan (opsional)",
    )

    _clean_comment = field_validator("comment")(clean_multiline)


class RatingOut(BaseModel):
    score: int
    comment: str | None
    created_at: datetime = Field(description="Waktu pertama kali memberi rating")


class DestinationRatingSummary(BaseModel):
    id: uuid.UUID
    avg_rating: float
    rating_count: int
    quality_score: float = Field(description="Skor kualitas fuzzy 0-100 (SDD 7.4)")


class RatingResult(BaseModel):
    """Rating saya + ringkasan rating destinasi setelah diperbarui."""

    rating: RatingOut
    destination: DestinationRatingSummary
