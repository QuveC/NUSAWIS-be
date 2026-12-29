"""Query rating. Tidak commit sendiri: dipanggil di dalam transaksi rating_service."""

import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.destination import DataStatus, Destination
from app.models.rating import Rating
from app.models.user import User


def lock_published_destination(db: Session, destination_id: uuid.UUID) -> bool:
    """Kunci baris destinasi (SELECT ... FOR UPDATE) sampai transaksi selesai.

    Rating untuk destinasi yang sama jadi diproses bergantian, sehingga rata-rata yang
    dihitung ulang tidak tertimpa request lain. Rating destinasi lain tetap paralel.
    Return False kalau destinasi tidak ada / belum PUBLISHED. (SQLite mengabaikan FOR UPDATE.)
    """
    stmt = (
        select(Destination.id)  # hanya id: FOR UPDATE tidak boleh dipakai dengan LEFT JOIN relasi
        .where(Destination.id == destination_id, Destination.status == DataStatus.PUBLISHED)
        .with_for_update()
    )
    return db.scalar(stmt) is not None


def get_by_user(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> Rating | None:
    return db.scalar(
        select(Rating).where(Rating.user_id == user_id, Rating.destination_id == destination_id)
    )


def published_id_by_slug(db: Session, slug: str) -> uuid.UUID | None:
    return db.scalar(
        select(Destination.id).where(Destination.slug == slug, Destination.status == DataStatus.PUBLISHED)
    )


def list_reviews(db: Session, destination_id: uuid.UUID, *, page: int, per_page: int) -> list[tuple[Rating, str]]:
    """(rating, nama user) satu wisata, terbaru dulu. `id` membuat urutan stabil antar halaman."""
    rows = db.execute(
        select(Rating, User.name)
        .join(User, User.id == Rating.user_id)
        .where(Rating.destination_id == destination_id)
        .order_by(Rating.created_at.desc(), Rating.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    return [(rating, name) for rating, name in rows]


def count_reviews(db: Session, destination_id: uuid.UUID) -> int:
    return db.scalar(select(func.count(Rating.id)).where(Rating.destination_id == destination_id)) or 0


def upsert(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID, score: int, comment: str | None) -> None:
    """Rating baru, atau ganti bintang & ulasan kalau user sudah pernah memberi rating."""
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = insert(Rating).values(
        user_id=user_id, destination_id=destination_id, score=score, comment=comment
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "destination_id"],
            set_={"score": stmt.excluded.score, "comment": stmt.excluded.comment},
        )
    )


def summarize(db: Session, destination_id: uuid.UUID) -> tuple[Decimal, int]:
    """(rata-rata 2 desimal, jumlah rating) dihitung langsung dari tabel ratings."""
    count, average = db.execute(
        select(func.count(Rating.id), func.avg(Rating.score)).where(
            Rating.destination_id == destination_id
        )
    ).one()
    if not count:
        return Decimal("0.00"), 0
    return Decimal(str(average)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), count


def save_summary(
    db: Session, destination_id: uuid.UUID, avg_rating: Decimal, rating_count: int, quality_score: float
) -> None:
    db.execute(
        update(Destination)
        .where(Destination.id == destination_id)
        .values(
            avg_rating=avg_rating,
            rating_count=rating_count,
            quality_score=Decimal(str(quality_score)),
            updated_at=Destination.updated_at,  # rating bukan perubahan data wisata
        )
        .execution_options(synchronize_session="fetch")
    )


def all_destination_ids(db: Session) -> list[uuid.UUID]:
    return list(db.scalars(select(Destination.id).order_by(Destination.id)))
