import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.business import ACTIVE_STATUSES, Business
from app.models.home import Category
from app.models.user import User
from app.schemas.business import BusinessCreate


def lock_owner(db: Session, owner_id: uuid.UUID) -> None:
    """Kunci baris user (SELECT ... FOR UPDATE) sampai commit/rollback.

    Pengajuan dari user yang sama jadi berurutan: request kedua menunggu yang pertama
    selesai, lalu melihat usaha yang baru dibuat. (SQLite mengabaikan FOR UPDATE; di sana
    index unik ux_businesses_owner_active yang menjaga aturannya.)
    """
    db.scalar(select(User.id).where(User.id == owner_id).with_for_update())


def has_active(db: Session, owner_id: uuid.UUID) -> bool:
    """Punya usaha PENDING / APPROVED?"""
    stmt = select(Business.id).where(
        Business.owner_id == owner_id, Business.status.in_(ACTIVE_STATUSES)
    )
    return db.scalar(stmt.limit(1)) is not None


def category_exists(db: Session, category_id: int) -> bool:
    return db.scalar(select(Category.id).where(Category.id == category_id)) is not None


def create(db: Session, owner_id: uuid.UUID, payload: BusinessCreate) -> Business:
    """Buat pengajuan baru berstatus PENDING. Tidak commit (dipanggil di dalam transaksi)."""
    business = Business(owner_id=owner_id, **payload.model_dump())
    db.add(business)
    db.flush()
    return business


def list_by_owner(db: Session, owner_id: uuid.UUID, *, limit: int) -> list[Business]:
    """Pengajuan milik user, terbaru dulu (index ix_businesses_owner_created)."""
    stmt = (
        select(Business)
        .where(Business.owner_id == owner_id)
        .order_by(Business.created_at.desc(), Business.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt))


def get_by_owner(db: Session, owner_id: uuid.UUID, business_id: uuid.UUID) -> Business | None:
    """Milik orang lain dianggap tidak ada (404), supaya keberadaannya tidak bocor."""
    stmt = select(Business).where(Business.id == business_id, Business.owner_id == owner_id)
    return db.scalar(stmt)
