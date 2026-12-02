"""POST /businesses, GET /businesses/me (SDD 8.2: ajukan usaha, cek status). Khusus User."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, only_user
from app.schemas.business import BusinessCreate, BusinessOut
from app.schemas.user import UserOut
from app.services import business_service

router = APIRouter(prefix="/businesses", tags=["Usaha"])


@router.post("", response_model=BusinessOut, status_code=status.HTTP_201_CREATED, summary="Ajukan usaha")
def submit_business(payload: BusinessCreate, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Pengajuan berstatus PENDING sampai diverifikasi Pengelola.
    Masih punya usaha PENDING / APPROVED -> 409."""
    return business_service.submit(db, user.id, payload)


@router.get("/me", response_model=BusinessOut, summary="Cek status verifikasi usaha saya")
def get_my_business(user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Pengajuan terbaru: PENDING, APPROVED, atau REJECTED (beserta alasannya).
    Belum pernah mengajukan -> 404."""
    return business_service.get_my_business(db, user.id)
