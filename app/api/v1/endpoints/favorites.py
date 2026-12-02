import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import favorite_rate_limit, get_current_user, get_db
from app.core.config import settings
from app.schemas.favorite import FavoritePage, FavoriteStatus
from app.schemas.user import UserOut
from app.services import favorite_service

# Khusus user login. Rate limit per akun.
router = APIRouter(
    prefix="/users/me/favorites",
    tags=["Favorites"],
    dependencies=[Depends(favorite_rate_limit)],
)


@router.get(
    "",
    response_model=FavoritePage,
    summary="Daftar wisata favorit saya (terbaru dulu, cursor pagination)",
    description=(
        "Hanya destinasi yang masih PUBLISHED yang ditampilkan. "
        "Pakai `next_cursor` dari respons sebelumnya untuk halaman berikutnya."
    ),
)
def list_favorites(
    limit: int = Query(
        default=settings.DESTINATION_PAGE_SIZE, ge=1, le=settings.DESTINATION_MAX_PAGE_SIZE
    ),
    cursor: str | None = Query(default=None, max_length=512),
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return favorite_service.get_favorite_page(db, user.id, limit=limit, cursor=cursor or None)


@router.get(
    "/{destination_id}",
    response_model=FavoriteStatus,
    summary="Cek apakah destinasi ini favorit saya (untuk ikon hati di halaman detail)",
)
def get_favorite_status(
    destination_id: uuid.UUID,
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return favorite_service.get_status(db, user.id, destination_id)


@router.put(
    "/{destination_id}",
    response_model=FavoriteStatus,
    summary="Tambah ke favorit",
    description=(
        "Idempoten: memanggil berulang kali tetap sukses dan tidak membuat duplikat. "
        "404 kalau destinasi tidak ada / belum PUBLISHED."
    ),
)
def add_favorite(
    destination_id: uuid.UUID,
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return favorite_service.add_favorite(db, user.id, destination_id)


@router.delete(
    "/{destination_id}",
    response_model=FavoriteStatus,
    summary="Hapus dari favorit",
    description="Idempoten: tetap sukses walaupun destinasi belum/sudah tidak jadi favorit.",
)
def remove_favorite(
    destination_id: uuid.UUID,
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return favorite_service.remove_favorite(db, user.id, destination_id)
