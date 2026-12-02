"""PUT, DELETE /me/favorites/:id (SDD 8.2). Khusus User."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, only_user
from app.schemas.favorite import FavoriteStatus
from app.schemas.user import UserOut
from app.services import favorite_service

router = APIRouter(prefix="/me/favorites", tags=["Favorit"])


@router.put("/{destination_id}", response_model=FavoriteStatus, summary="Tambah ke favorit")
def add_favorite(destination_id: uuid.UUID, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Memanggil berulang kali tetap sukses. Wisata tidak ada / belum PUBLISHED -> 404."""
    return favorite_service.add_favorite(db, user.id, destination_id)


@router.delete("/{destination_id}", response_model=FavoriteStatus, summary="Hapus dari favorit")
def remove_favorite(destination_id: uuid.UUID, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Memanggil berulang kali tetap sukses."""
    return favorite_service.remove_favorite(db, user.id, destination_id)
