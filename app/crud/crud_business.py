import uuid
from datetime import datetime

from sqlalchemy import func, select, true, update
from sqlalchemy.orm import Session, selectinload

from app.models.business import ACTIVE_STATUSES, Business, BusinessStatus
from app.models.destination import Category
from app.models.user import User
from app.schemas.business import BusinessCreate


def lock_owner(db: Session, owner_id: uuid.UUID) -> None:
    """Kunci baris user (SELECT ... FOR UPDATE) sampai transaksi selesai.

    Pengajuan dari user yang sama jadi diproses bergantian: request kedua menunggu
    yang pertama selesai, lalu melihat usaha yang baru dibuat.
    """
    db.scalar(select(User.id).where(User.id == owner_id).with_for_update())


def has_active(db: Session, owner_id: uuid.UUID) -> bool:
    """Punya usaha PENDING atau APPROVED?"""
    stmt = select(Business.id).where(Business.owner_id == owner_id, Business.status.in_(ACTIVE_STATUSES))
    return db.scalar(stmt.limit(1)) is not None


def category_exists(db: Session, category_id: int) -> bool:
    return db.scalar(select(Category.id).where(Category.id == category_id)) is not None


def create(db: Session, owner_id: uuid.UUID, payload: BusinessCreate) -> Business:
    """Pengajuan baru berstatus PENDING. Tidak commit (dipanggil di dalam transaksi)."""
    business = Business(owner_id=owner_id, **payload.model_dump())
    db.add(business)
    db.flush()
    return business


def get_latest_by_owner(db: Session, owner_id: uuid.UUID) -> Business | None:
    """Pengajuan terbaru milik user (usaha aktif, atau yang terakhir ditolak)."""
    stmt = (
        select(Business)
        .where(Business.owner_id == owner_id)
        .order_by(Business.created_at.desc(), Business.id.desc())
        .limit(1)
    )
    return db.scalar(stmt)


# ---------------- Verifikasi (Pengelola / Admin) ----------------


def _status_filter(status: BusinessStatus | None):
    return true() if status is None else Business.status == status


def count_for_review(db: Session, status: BusinessStatus | None) -> int:
    return db.scalar(select(func.count()).select_from(Business).where(_status_filter(status))) or 0


def list_for_review(
    db: Session, status: BusinessStatus | None, *, page: int, per_page: int
) -> list[Business]:
    """PENDING: terlama dulu (antrian verifikasi). Lainnya: terbaru dulu."""
    order = (
        [Business.created_at.asc(), Business.id.asc()]
        if status == BusinessStatus.PENDING
        else [Business.created_at.desc(), Business.id.desc()]
    )
    stmt = (
        select(Business)
        .options(selectinload(Business.owner), selectinload(Business.reviewer))
        .where(_status_filter(status))
        .order_by(*order)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    return list(db.scalars(stmt).unique())


def get_for_review(db: Session, business_id: uuid.UUID) -> Business | None:
    stmt = (
        select(Business)
        .options(selectinload(Business.owner), selectinload(Business.reviewer))
        .where(Business.id == business_id)
        .execution_options(populate_existing=True)
    )
    return db.scalars(stmt).unique().first()


def lock_status(db: Session, business_id: uuid.UUID) -> BusinessStatus | None:
    """Kunci pengajuan (FOR UPDATE) supaya dua Pengelola tidak memutuskan bersamaan."""
    return db.scalar(select(Business.status).where(Business.id == business_id).with_for_update())


def destination_linked_elsewhere(db: Session, destination_id: uuid.UUID, business_id: uuid.UUID) -> bool:
    stmt = select(Business.id).where(Business.destination_id == destination_id, Business.id != business_id)
    return db.scalar(stmt.limit(1)) is not None


def set_decision(
    db: Session,
    business_id: uuid.UUID,
    *,
    status: BusinessStatus,
    reject_reason: str | None,
    destination_id: uuid.UUID | None,
    reviewer_id: uuid.UUID,
    reviewed_at: datetime,
) -> None:
    db.execute(
        update(Business)
        .where(Business.id == business_id)
        .values(
            status=status,
            reject_reason=reject_reason,
            destination_id=destination_id,
            reviewed_by=reviewer_id,
            reviewed_at=reviewed_at,
        )
        .execution_options(synchronize_session="fetch")
    )
    db.flush()


def get_approved_by_owner(db: Session, owner_id: uuid.UUID) -> Business | None:
    """Usaha APPROVED milik user (paling banyak satu, lihat ux_businesses_owner_active)."""
    stmt = select(Business).where(Business.owner_id == owner_id, Business.status == BusinessStatus.APPROVED)
    return db.scalars(stmt.limit(1)).first()
