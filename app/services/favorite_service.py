"""Favorit wisata (SDD 8.2: PUT, DELETE /me/favorites/:id).

Keduanya idempoten: memanggil berulang kali tetap sukses dengan hasil yang sama.
"""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import invalidate_user_recommendations
from app.core.errors import NotFound
from app.crud import crud_destination, crud_favorite
from app.schemas.favorite import FavoriteStatus

DESTINATION_NOT_FOUND = "Destinasi tidak ditemukan"


def add_favorite(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> FavoriteStatus:
    if not crud_destination.is_published(db, destination_id):
        raise NotFound(DESTINATION_NOT_FOUND)
    try:
        crud_favorite.add(db, user_id, destination_id)
    except IntegrityError:
        db.rollback()  # destinasi terhapus di antara pengecekan dan simpan
        raise NotFound(DESTINATION_NOT_FOUND)
    invalidate_user_recommendations(user_id)  # SDD 4.4
    return FavoriteStatus(destination_id=destination_id, is_favorite=True)


def remove_favorite(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> FavoriteStatus:
    # Status destinasi tidak dicek, supaya favorit wisata yang sudah ditarik tetap bisa dihapus.
    crud_favorite.remove(db, user_id, destination_id)
    invalidate_user_recommendations(user_id)  # SDD 4.4
    return FavoriteStatus(destination_id=destination_id, is_favorite=False)
