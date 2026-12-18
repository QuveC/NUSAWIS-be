"""Tabel operasional Pengelola (SDD 5.2): penugasan wisata dan log pengunjung.

Kedua tabel sudah ada di database tim (lihat sql/007_pengelola.sql untuk index dan
pengecekan kolom). Model hanya memetakan kolom yang dipakai aplikasi.
"""

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DestinationManager(Base):
    """Pengelola yang memegang sebuah wisata. Satu Pengelola boleh banyak wisata (SDD D-03)."""

    __tablename__ = "destination_managers"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), primary_key=True
    )


class VisitType(str, enum.Enum):
    IN = "IN"  # pengunjung masuk
    OUT = "OUT"  # pengunjung keluar


class VisitorLog(Base):
    """Satu catatan pengunjung masuk/keluar yang diinput Pengelola (SDD 7.3)."""

    __tablename__ = "visitor_logs"
    __table_args__ = (
        CheckConstraint("count > 0", name="ck_visitor_logs_count"),
        Index("ix_visitor_logs_destination_recorded", "destination_id", "recorded_at"),  # SDD 5.4
    )

    # BIGSERIAL di Postgres; INTEGER di SQLite supaya tetap auto-increment saat test.
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False
    )
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    type: Mapped[VisitType] = mapped_column(Enum(VisitType, name="visit_type"), nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    # Diisi aplikasi (UTC) supaya batas hari sama di Postgres & SQLite.
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
