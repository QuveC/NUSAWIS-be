import uuid
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import delete, func, literal, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Row
from sqlalchemy.orm import Session

from app.models.home import DataStatus, Destination
from app.models.rating import Rating
from app.models.user import User

_TWO_PLACES = Decimal("0.01")


def lock_destination(
    db: Session, destination_id: uuid.UUID, *, only_published: bool
) -> bool:
    """Kunci baris destinasi (SELECT ... FOR UPDATE) sampai commit/rollback.

    Semua perubahan rating untuk destinasi yang sama jadi berurutan, sehingga
    avg_rating & rating_count yang dihitung ulang tidak tertimpa request lain.
    Hanya kolom id yang dipilih: FOR UPDATE tidak boleh dipakai bersama LEFT JOIN
    relasi lazy="joined" milik Destination. (SQLite mengabaikan FOR UPDATE.)
    Return False kalau destinasi tidak ada (atau belum PUBLISHED bila diminta).
    """
    stmt = select(Destination.id).where(Destination.id == destination_id)
    if only_published:
        stmt = stmt.where(Destination.status == DataStatus.PUBLISHED)
    return db.scalar(stmt.with_for_update()) is not None


def get_summary(db: Session, destination_id: uuid.UUID) -> tuple[Decimal, int] | None:
    """(avg_rating, rating_count) destinasi PUBLISHED, atau None kalau tidak ada."""
    row = db.execute(
        select(Destination.avg_rating, Destination.rating_count).where(
            Destination.id == destination_id, Destination.status == DataStatus.PUBLISHED
        )
    ).first()
    if row is None:
        return None
    return row[0] or Decimal(0), row[1] or 0


def get_by_user(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> Rating | None:
    return db.scalar(
        select(Rating).where(Rating.user_id == user_id, Rating.destination_id == destination_id)
    )


def upsert(
    db: Session, user_id: uuid.UUID, destination_id: uuid.UUID, score: int, comment: str | None
) -> None:
    """Rating baru, atau ganti score & comment kalau user sudah pernah memberi rating.

    created_at lama dipertahankan. Tidak commit: dipanggil di dalam transaksi
    yang sudah mengunci destinasi.
    """
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    # id & created_at diisi default kolom (Python) di model.
    stmt = insert(Rating).values(
        user_id=user_id, destination_id=destination_id, score=score, comment=comment
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "destination_id"],
        set_={"score": stmt.excluded.score, "comment": stmt.excluded.comment},
    )
    db.execute(stmt)


def remove(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> None:
    """Tidak commit (lihat upsert)."""
    db.execute(
        delete(Rating).where(Rating.user_id == user_id, Rating.destination_id == destination_id)
    )


def refresh_summary(db: Session, destination_id: uuid.UUID) -> tuple[Decimal, int]:
    """Hitung ulang avg_rating & rating_count destinasi dari tabel ratings.

    Dihitung ulang penuh (bukan +1/-1) supaya angka selalu cocok dengan isi tabel.
    Murah: memakai index (destination_id, ...) dan hanya untuk satu destinasi.
    updated_at sengaja tidak diubah: rating bukan perubahan data destinasi.
    """
    count, average = db.execute(
        select(func.count(Rating.id), func.avg(Rating.score)).where(
            Rating.destination_id == destination_id
        )
    ).one()
    avg_rating = (
        Decimal(str(average)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
        if count
        else Decimal("0.00")
    )
    db.execute(
        update(Destination)
        .where(Destination.id == destination_id)
        .values(
            avg_rating=avg_rating,
            rating_count=count,
            updated_at=Destination.updated_at,  # cegah onupdate=now()
        )
        .execution_options(synchronize_session="fetch")
    )
    return avg_rating, count


def list_reviews(
    db: Session,
    destination_id: uuid.UUID,
    *,
    limit: int,
    after: Sequence[Any] | None = None,
) -> list[Row]:
    """Ulasan satu destinasi, terbaru dulu, dengan keyset pagination.

    `after` = (created_at, id) baris terakhir halaman sebelumnya.
    Memakai index ix_ratings_destination_created.
    """
    keys = (Rating.created_at, Rating.id)
    conditions = [Rating.destination_id == destination_id]
    if after is not None:
        last = tuple_(*[literal(value, type_=key.type) for key, value in zip(keys, after)])
        conditions.append(tuple_(*keys) < last)

    stmt = (
        select(
            Rating.id,
            User.name.label("user_name"),
            Rating.score,
            Rating.comment,
            Rating.created_at,
        )
        .join(User, User.id == Rating.user_id)
        .where(*conditions)
        .order_by(*[key.desc() for key in keys])
        .limit(limit)
    )
    return list(db.execute(stmt))


def count_reviews(db: Session, destination_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(Rating).where(Rating.destination_id == destination_id)
        )
        or 0
    )
