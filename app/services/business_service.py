"""Ajukan usaha & cek status verifikasi (SDD 8.2: POST /businesses, GET /businesses/me).

Aturan (diputuskan tim 1 Des 2026):
- Satu usaha per user: selama punya usaha PENDING atau APPROVED, tidak bisa mengajukan lagi.
- Pengajuan REJECTED final: tidak bisa diubah. User boleh mengajukan usaha baru.
- Status, destination_id, dan data verifikasi diisi Pengelola, bukan user.
"""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.crud import crud_business
from app.schemas.business import BusinessCreate, BusinessOut

ALREADY_HAS_BUSINESS = "Kamu sudah punya usaha yang sedang diverifikasi atau sudah disetujui"
CATEGORY_NOT_FOUND = {"category_id": "Kategori tidak ditemukan"}


def submit(db: Session, owner_id: uuid.UUID, payload: BusinessCreate) -> BusinessOut:
    try:
        crud_business.lock_owner(db, owner_id)  # pengajuan user yang sama diproses bergantian
        if crud_business.has_active(db, owner_id):
            raise Conflict(ALREADY_HAS_BUSINESS)
        if not crud_business.category_exists(db, payload.category_id):
            raise ValidationFailed(CATEGORY_NOT_FOUND)
        business = crud_business.create(db, owner_id, payload)
        db.commit()
    except IntegrityError:
        # Ditolak database: pengajuan lain masuk bersamaan (index ux_businesses_owner_active)
        # atau kategori terhapus di tengah proses.
        db.rollback()
        if crud_business.has_active(db, owner_id):
            raise Conflict(ALREADY_HAS_BUSINESS)
        raise ValidationFailed(CATEGORY_NOT_FOUND)
    except Exception:
        db.rollback()
        raise
    db.refresh(business)
    return BusinessOut.model_validate(business)


def get_my_business(db: Session, owner_id: uuid.UUID) -> BusinessOut:
    """Pengajuan terbaru milik user beserta statusnya."""
    business = crud_business.get_latest_by_owner(db, owner_id)
    if business is None:
        raise NotFound("Belum ada pengajuan usaha")
    return BusinessOut.model_validate(business)
