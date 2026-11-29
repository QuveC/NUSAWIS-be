import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, literal, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, load_only

from app.crud.crud_home import CARD_COLUMNS
from app.models.favorite import Favorite
from app.models.home import DataStatus, Destination


def is_published_destination(db: Session, destination_id: uuid.UUID) -> bool:
    stmt = select(Destination.id).where(
        Destination.id == destination_id, Destination.status == DataStatus.PUBLISHED
    )
    return db.scalar(stmt) is not None


def exists(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> bool:
    stmt = select(Favorite.destination_id).where(
        Favorite.user_id == user_id, Favorite.destination_id == destination_id
    )
    return db.scalar(stmt) is not None


def add(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> None:
    """Tambah favorit. Sudah ada -> tidak berubah (created_at lama dipertahankan).

    ON CONFLICT DO NOTHING: dua request bersamaan (mis. tombol ditekan dua kali)
    tidak berakhir dengan error duplikat.
    """
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = (
        insert(Favorite)
        .values(user_id=user_id, destination_id=destination_id)
        .on_conflict_do_nothing(index_elements=["user_id", "destination_id"])
    )
    db.execute(stmt)
    db.commit()


def remove(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> None:
    db.execute(
        delete(Favorite).where(
            Favorite.user_id == user_id, Favorite.destination_id == destination_id
        )
    )
    db.commit()


def _visible(user_id: uuid.UUID) -> tuple:
    # Destinasi yang sudah tidak PUBLISHED disembunyikan (detailnya pun 404),
    # tapi barisnya tetap disimpan: muncul lagi kalau destinasi diterbitkan ulang.
    return (Favorite.user_id == user_id, Destination.status == DataStatus.PUBLISHED)


def list_cards(
    db: Session,
    user_id: uuid.UUID,
    *,
    limit: int,
    after: Sequence[Any] | None = None,
) -> list[tuple[Destination, datetime]]:
    """Favorit user (versi kartu), terbaru dulu, dengan keyset pagination.

    `after` = (created_at, destination_id) baris terakhir halaman sebelumnya.
    Return: list (destinasi, waktu_difavoritkan).
    """
    conditions = list(_visible(user_id))
    keys = (Favorite.created_at, Favorite.destination_id)
    if after is not None:
        last = tuple_(*[literal(value, type_=key.type) for key, value in zip(keys, after)])
        conditions.append(tuple_(*keys) < last)

    stmt = (
        select(Destination, Favorite.created_at)
        .join(Favorite, Favorite.destination_id == Destination.id)
        .options(load_only(*CARD_COLUMNS))
        .where(*conditions)
        .order_by(*[key.desc() for key in keys])
        .limit(limit)
    )
    return [(row[0], row[1]) for row in db.execute(stmt)]


def count(db: Session, user_id: uuid.UUID) -> int:
    stmt = (
        select(func.count())
        .select_from(Favorite)
        .join(Destination, Favorite.destination_id == Destination.id)
        .where(*_visible(user_id))
    )
    return db.scalar(stmt) or 0
