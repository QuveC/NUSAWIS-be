"""Ajukan usaha & cek status verifikasi (SDD 8.2: POST /businesses, GET /businesses/me).

Aturan (diputuskan tim 1 Des 2026):
- Satu usaha per user: selama punya usaha PENDING atau APPROVED, tidak bisa mengajukan lagi.
- Pengajuan REJECTED final: tidak bisa diubah. User boleh mengajukan usaha baru.
- Status, destination_id, dan data verifikasi diisi Pengelola, bukan user.
"""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utc_now
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.crud import crud_business, crud_operations
from app.models.business import BusinessStatus
from app.schemas.business import BusinessCreate, BusinessOut, BusinessReview, BusinessReviewOut
from app.services import audit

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


# ---------------- Verifikasi (Pengelola / Admin, SDD 8.2) ----------------
#
# Aturan (diputuskan tim 4 Des 2026):
# - Semua Pengelola dan Admin boleh memverifikasi semua pengajuan.
# - Hanya pengajuan PENDING yang bisa diputuskan; keputusan final.
# - APPROVED hanya mengubah status. destination_id opsional: menautkan ke wisata yang sudah
#   ada (satu wisata hanya untuk satu usaha). Wisata baru tetap dibuat Admin (SDD D-07).

BUSINESS_NOT_FOUND = "Pengajuan usaha tidak ditemukan"


def _review_out(business) -> BusinessReviewOut:
    return BusinessReviewOut.model_validate(business)


def list_for_review(db: Session, status: BusinessStatus | None, *, page: int, per_page: int) -> dict:
    total = crud_business.count_for_review(db, status)
    rows = []
    if total > (page - 1) * per_page:
        rows = crud_business.list_for_review(db, status, page=page, per_page=per_page)
    return {
        "data": [_review_out(b) for b in rows],
        "meta": {"page": page, "per_page": per_page, "total": total},
    }


def get_for_review(db: Session, business_id: uuid.UUID) -> BusinessReviewOut:
    business = crud_business.get_for_review(db, business_id)
    if business is None:
        raise NotFound(BUSINESS_NOT_FOUND)
    return _review_out(business)


def review(
    db: Session, reviewer_id: uuid.UUID, business_id: uuid.UUID, payload: BusinessReview
) -> BusinessReviewOut:
    destination_taken = {"destination_id": "Destinasi ini sudah ditautkan ke usaha lain"}
    try:
        current = crud_business.lock_status(db, business_id)
        if current is None:
            raise NotFound(BUSINESS_NOT_FOUND)
        if current != BusinessStatus.PENDING:
            raise Conflict(f"Pengajuan usaha sudah diputuskan ({current.value})")
        if payload.destination_id is not None:
            if not crud_operations.destination_exists(db, payload.destination_id):
                raise ValidationFailed({"destination_id": "Destinasi tidak ditemukan"})
            if crud_business.destination_linked_elsewhere(db, payload.destination_id, business_id):
                raise ValidationFailed(destination_taken)
        audit.record(
            db,
            entity_type="business",
            entity_id=business_id,
            action="REVIEW",
            actor_id=reviewer_id,
            before={"status": current.value},
            after={
                "status": payload.status,
                "reject_reason": payload.reject_reason,
                "destination_id": audit.to_json(payload.destination_id),
            },
        )
        crud_business.set_decision(
            db,
            business_id,
            status=BusinessStatus(payload.status),
            reject_reason=payload.reject_reason,
            destination_id=payload.destination_id,
            reviewer_id=reviewer_id,
            reviewed_at=utc_now(),
        )
        db.commit()
    except IntegrityError:
        db.rollback()  # destination_id UNIQUE: ditautkan bersamaan oleh Pengelola lain
        raise ValidationFailed(destination_taken)
    except Exception:
        db.rollback()
        raise
    return get_for_review(db, business_id)
