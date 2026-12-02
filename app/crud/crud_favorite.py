import uuid

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.favorite import Favorite


def add(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> None:
    """Tambah favorit. Kalau sudah ada, tidak terjadi apa-apa.

    ON CONFLICT DO NOTHING: tombol yang tertekan dua kali tidak menghasilkan error duplikat.
    """
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(
        insert(Favorite)
        .values(user_id=user_id, destination_id=destination_id)
        .on_conflict_do_nothing(index_elements=["user_id", "destination_id"])
    )
    db.commit()


def remove(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> None:
    db.execute(
        delete(Favorite).where(Favorite.user_id == user_id, Favorite.destination_id == destination_id)
    )
    db.commit()
