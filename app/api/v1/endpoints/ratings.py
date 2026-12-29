"""POST /destinations/:id/ratings (SDD 8.2, khusus User) dan daftar ulasan publik."""

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_optional_user, only_user
from app.core.config import settings
from app.schemas.common import Page
from app.schemas.rating import RatingIn, RatingResult, ReviewOut
from app.schemas.user import UserOut
from app.services import rating_service

router = APIRouter(prefix="/destinations", tags=["Rating"])


@router.get("/{slug}/ratings", response_model=Page[ReviewOut], summary="Daftar ulasan wisata")
def list_reviews(
    slug: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(settings.PAGE_SIZE, ge=1, le=settings.MAX_PAGE_SIZE),
    user: UserOut | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Publik, terbaru dulu. Nama pemberi rating disamarkan (`Budi S.`); email dan id user
    tidak dikirim. Wisata yang belum PUBLISHED -> 404."""
    return rating_service.list_reviews(db, slug, user.id if user else None, page=page, per_page=per_page)


@router.post(
    "/{destination_id}/ratings",
    response_model=RatingResult,
    status_code=status.HTTP_201_CREATED,
    summary="Beri rating wisata",
)
def rate_destination(
    destination_id: uuid.UUID,
    payload: RatingIn,
    response: Response,
    user: UserOut = Depends(only_user),
    db: Session = Depends(get_db),
):
    """Satu rating per user per wisata. Mengirim lagi = mengubah rating lama
    (201 kalau rating baru, 200 kalau mengubah). Respons berisi rata-rata, jumlah
    rating, dan quality_score terbaru destinasi."""
    result, is_new = rating_service.rate_destination(db, user.id, destination_id, payload)
    if not is_new:
        response.status_code = status.HTTP_200_OK
    return result
