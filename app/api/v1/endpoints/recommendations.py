"""GET /recommendations (SDD 8.2). Tamu mendapat rekomendasi global, User rekomendasi personal."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_optional_user
from app.core.config import settings
from app.schemas.recommendation import RecommendationList
from app.schemas.user import UserOut
from app.services import recommendation_service

router = APIRouter(prefix="/recommendations", tags=["Rekomendasi"])


@router.get("", response_model=RecommendationList, summary="Rekomendasi wisata")
def get_recommendations(
    limit: int = Query(settings.RECO_DEFAULT_LIMIT, ge=1, le=settings.RECO_MAX_LIMIT),
    user: UserOut | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Boleh tanpa login.

    - Tamu / akun tanpa favorit & rating: skor global (kualitas, keramaian, popularitas).
    - User: ditambah preferensi dari favorit & rating >= 4. Wisata yang sudah dirating tidak
      direkomendasikan lagi.
    - Di 10 teratas maksimal 3 wisata per kategori, dan 1 slot untuk wisata yang ulasannya < 3.

    Hasil di-cache 10 menit; favorit / rating baru langsung memperbarui rekomendasi user.
    """
    return recommendation_service.get_recommendations(db, user, limit)
