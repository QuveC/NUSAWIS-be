"""Pendaftaran usaha & cek status verifikasi (sisi User).

Aturan:
- Hanya role USER. (Pelaku Usaha tetap role USER yang punya usaha APPROVED.)
- Satu usaha per user: selama punya usaha PENDING atau APPROVED, tidak bisa mengajukan lagi.
- Pengajuan yang REJECTED final: tidak bisa diubah, hanya dilihat beserta alasannya.
  Karena tidak lagi punya usaha PENDING/APPROVED, user boleh mengisi form baru.
- User tidak bisa mengisi status, destination_id, atau data verifikasi: semua diisi
  Pengelola saat verifikasi (fitur Pengelola).
"""

import uuid

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.crud import crud_business
from app.schemas.business import BusinessCreate, BusinessOut, MyBusinesses

ALREADY_HAS_BUSINESS = HTTPException(
    status_code=status.HTTP_409_CONFLICT,
    detail="Kamu sudah punya usaha yang sedang diverifikasi atau sudah disetujui",
)
CATEGORY_NOT_FOUND = HTTPException(
    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Kategori tidak ditemukan"
)
BUSINESS_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="Pengajuan usaha tidak ditemukan"
)


def submit(db: Session, owner_id: uuid.UUID, payload: BusinessCreate) -> BusinessOut:
    try:
        crud_business.lock_owner(db, owner_id)
        if crud_business.has_active(db, owner_id):
            raise ALREADY_HAS_BUSINESS
        if not crud_business.category_exists(db, payload.category_id):
            raise CATEGORY_NOT_FOUND
        business = crud_business.create(db, owner_id, payload)
        db.commit()
    except IntegrityError:
        # Lolos pengecekan tapi ditolak database: pengajuan lain masuk bersamaan
        # (index unik ux_businesses_owner_active) atau kategori terhapus (FK).
        db.rollback()
        if crud_business.has_active(db, owner_id):
            raise ALREADY_HAS_BUSINESS
        raise CATEGORY_NOT_FOUND
    except Exception:
        db.rollback()
        raise
    db.refresh(business)
    return BusinessOut.model_validate(business)


def get_mine(db: Session, owner_id: uuid.UUID) -> MyBusinesses:
    items = crud_business.list_by_owner(db, owner_id, limit=settings.BUSINESS_HISTORY_LIMIT)
    return MyBusinesses(
        can_apply=not crud_business.has_active(db, owner_id),
        items=[BusinessOut.model_validate(b) for b in items],
    )


def get_one(db: Session, owner_id: uuid.UUID, business_id: uuid.UUID) -> BusinessOut:
    business = crud_business.get_by_owner(db, owner_id, business_id)
    if business is None:
        raise BUSINESS_NOT_FOUND
    return BusinessOut.model_validate(business)
