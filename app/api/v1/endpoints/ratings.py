"""POST /destinations/:id/ratings (SDD 8.2). Khusus User."""

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, only_user
from app.schemas.rating import RatingIn, RatingResult
from app.schemas.user import UserOut
from app.services import rating_service

router = APIRouter(prefix="/destinations", tags=["Rating"])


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
