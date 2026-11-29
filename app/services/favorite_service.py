"""Wisata favorit user (khusus user login).

Data favorit per user, jadi tidak di-cache Redis: query-nya selalu lewat index
(user_id, created_at, destination_id) dan ukuran halaman dibatasi.
"""

import uuid
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.crud import crud_favorite
from app.models.home import Destination
from app.schemas.favorite import FavoriteCard, FavoritePage, FavoriteStatus
from app.schemas.home import DestinationCard
from app.services.home_service import decode_cursor, encode_cursor

CURSOR_KIND = "favorites"

DESTINATION_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="Destinasi tidak ditemukan"
)


def _card(destination: Destination, favorited_at: datetime) -> FavoriteCard:
    card = DestinationCard.model_validate(destination)
    return FavoriteCard(**card.model_dump(), favorited_at=favorited_at)


def get_status(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> FavoriteStatus:
    return FavoriteStatus(
        destination_id=destination_id,
        is_favorite=crud_favorite.exists(db, user_id, destination_id),
    )


def add_favorite(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> FavoriteStatus:
    """Idempoten: menambahkan yang sudah jadi favorit tetap sukses."""
    if not crud_favorite.is_published_destination(db, destination_id):
        raise DESTINATION_NOT_FOUND
    try:
        crud_favorite.add(db, user_id, destination_id)
    except IntegrityError:
        # Destinasi terhapus di antara pengecekan dan insert (FK gagal).
        db.rollback()
        raise DESTINATION_NOT_FOUND
    return FavoriteStatus(destination_id=destination_id, is_favorite=True)


def remove_favorite(
    db: Session, user_id: uuid.UUID, destination_id: uuid.UUID
) -> FavoriteStatus:
    """Idempoten. Tidak mengecek status destinasi supaya favorit untuk destinasi yang
    sudah tidak terbit tetap bisa dihapus."""
    crud_favorite.remove(db, user_id, destination_id)
    return FavoriteStatus(destination_id=destination_id, is_favorite=False)


def get_favorite_page(
    db: Session, user_id: uuid.UUID, *, limit: int, cursor: str | None
) -> FavoritePage:
    after = decode_cursor(cursor, CURSOR_KIND) if cursor else None
    # Ambil limit+1 baris: baris ekstra hanya penanda "masih ada halaman berikutnya".
    rows = crud_favorite.list_cards(db, user_id, limit=limit + 1, after=after)
    has_more = len(rows) > limit
    rows = rows[:limit]

    total = None
    if cursor is None:
        total = crud_favorite.count(db, user_id) if has_more else len(rows)

    next_cursor = None
    if has_more:
        last_destination, last_favorited_at = rows[-1]
        next_cursor = encode_cursor(CURSOR_KIND, [last_favorited_at, last_destination.id])

    return FavoritePage(
        items=[_card(destination, favorited_at) for destination, favorited_at in rows],
        total=total,
        limit=limit,
        has_more=has_more,
        next_cursor=next_cursor,
    )
