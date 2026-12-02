import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    get_db,
    get_optional_user,
    home_rate_limit,
    rating_rate_limit,
)
from app.core.config import settings
from app.schemas.rating import MyRatingStatus, RatingIn, ReviewPage
from app.schemas.user import UserOut
from app.services import rating_service

# Rating milik user login. Rate limit per akun.
router = APIRouter(
    prefix="/users/me/ratings",
    tags=["Ratings"],
    dependencies=[Depends(rating_rate_limit)],
)

# Daftar ulasan publik per destinasi (ikut rate limit /home: tamu per IP, user per akun).
public_router = APIRouter(
    prefix="/home", tags=["Ratings"], dependencies=[Depends(home_rate_limit)]
)


@router.get(
    "/{destination_id}",
    response_model=MyRatingStatus,
    summary="Rating saya untuk destinasi ini (+ rata-rata & jumlah rating destinasi)",
    description="`my_rating = null` kalau belum memberi rating. 404 kalau destinasi tidak ada / belum PUBLISHED.",
)
def get_my_rating(
    destination_id: uuid.UUID,
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return rating_service.get_my_rating(db, user.id, destination_id)


@router.put(
    "/{destination_id}",
    response_model=MyRatingStatus,
    summary="Beri atau ubah rating (1-5 bintang + ulasan opsional)",
    description=(
        "Satu rating per user per destinasi: kalau sudah pernah memberi rating, "
        "bintang & ulasan lama diganti. Respons berisi rata-rata & jumlah rating terbaru. "
        "404 kalau destinasi tidak ada / belum PUBLISHED."
    ),
)
def set_rating(
    destination_id: uuid.UUID,
    payload: RatingIn,
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return rating_service.set_rating(db, user.id, destination_id, payload)


@router.delete(
    "/{destination_id}",
    response_model=MyRatingStatus,
    summary="Hapus rating saya",
    description="Idempoten: tetap sukses walaupun belum pernah memberi rating.",
)
def delete_rating(
    destination_id: uuid.UUID,
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return rating_service.delete_rating(db, user.id, destination_id)


@public_router.get(
    "/destinations/{destination_id}/ratings",
    response_model=ReviewPage,
    summary="Daftar ulasan destinasi (terbaru dulu, cursor pagination)",
    description=(
        "Boleh diakses tanpa login. Tamu hanya mendapat halaman pertama "
        f"(maks. {settings.REVIEW_PAGE_SIZE} ulasan, `locked = true` kalau masih ada) "
        "dan tidak bisa memakai `cursor` (401). "
        "Rata-rata & jumlah rating ada di detail destinasi (`avg_rating`, `rating_count`)."
    ),
)
def list_reviews(
    destination_id: uuid.UUID,
    response: Response,
    limit: int = Query(
        default=settings.REVIEW_PAGE_SIZE, ge=1, le=settings.REVIEW_MAX_PAGE_SIZE
    ),
    cursor: str | None = Query(default=None, max_length=512),
    user: UserOut | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store" if user else "public, max-age=30"
    response.headers["Vary"] = "Authorization"
    return rating_service.get_review_page(
        db, destination_id, user, limit=limit, cursor=cursor or None
    )
