from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.destination import DestinationListItem


class RecommendationItem(DestinationListItem):
    score: float = Field(description="Skor rekomendasi 0-1 (SDD 7.5)")


class RecommendationMeta(BaseModel):
    mode: Literal["personal", "global"] = Field(
        description="global = tamu / belum ada favorit & rating; personal = berdasarkan profil user"
    )
    interactions: int = Field(description="Jumlah favorit + rating user (n)")
    personal_weight: float = Field(description="a = min(1, n/5): porsi skor personal")
    total: int


class RecommendationList(BaseModel):
    data: list[RecommendationItem]
    meta: RecommendationMeta
