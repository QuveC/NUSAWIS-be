import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Rating(Base):
    """Rating + ulasan user untuk satu destinasi. Satu baris per (user, destinasi).

    Tabel sudah ada di database; index daftar ulasan dibuat lewat
    sql/003_ratings_index.sql. Definisi di sini harus sama.
    """

    __tablename__ = "ratings"
    __table_args__ = (
        UniqueConstraint("user_id", "destination_id", name="ratings_user_id_destination_id_key"),
        CheckConstraint("score >= 1 AND score <= 5", name="ratings_score_check"),
        Index("ix_ratings_destination_created", "destination_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False
    )
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    # Diisi app supaya presisinya sama di Postgres & SQLite (ikut jadi kunci cursor).
    # Tidak berubah saat rating diedit: posisi ulasan di daftar tetap.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
