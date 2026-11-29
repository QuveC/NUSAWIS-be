import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Favorite(Base):
    """Wisata favorit user. Satu baris per (user, destinasi).

    Kolom created_at & index dibuat lewat sql/002_favorites_created_at.sql;
    definisi di sini harus sama.
    """

    __tablename__ = "favorites"
    __table_args__ = (
        Index("ix_favorites_user_created", "user_id", "created_at", "destination_id"),
        Index("ix_favorites_destination", "destination_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), primary_key=True
    )
    # Diisi app (bukan hanya now() di DB) supaya presisinya sama di Postgres & SQLite:
    # nilai ini ikut jadi kunci cursor halaman berikutnya.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
