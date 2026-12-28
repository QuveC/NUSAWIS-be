from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.destination import CategoryOut, DestinationListItem, DistrictOut


class RecommendationItem(DestinationListItem):
    score: float = Field(description="Skor rekomendasi 0-1 (SDD 7.5)")
    quality_score: float = Field(description="Skor kualitas fuzzy 0-100 (SDD 7.4)")


class ProfileDestination(BaseModel):
    """Wisata yang difavoritkan / dirating user, untuk menjelaskan rekomendasinya."""

    slug: str
    name: str
    category: CategoryOut
    district: DistrictOut


class ProfileRating(ProfileDestination):
    score: int = Field(ge=1, le=5)


class RecommendationProfile(BaseModel):
    favorites: list[ProfileDestination]
    ratings: list[ProfileRating]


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
    profile: RecommendationProfile | None = Field(
        None, description="Favorit & rating user yang login. null = tamu / Pengelola / Admin"
    )
