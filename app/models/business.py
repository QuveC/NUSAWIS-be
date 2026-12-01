import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base
from app.models.home import Category


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class BusinessStatus(str, enum.Enum):
    PENDING = "PENDING"  # menunggu verifikasi Pengelola
    APPROVED = "APPROVED"  # disetujui -> user jadi Pelaku Usaha
    REJECTED = "REJECTED"  # ditolak (final), wajib ada reject_reason


# Usaha yang masih "aktif" milik user: satu user hanya boleh punya satu.
ACTIVE_STATUSES = (BusinessStatus.PENDING, BusinessStatus.APPROVED)
_ACTIVE_WHERE = text("status IN ('PENDING', 'APPROVED')")


class Business(Base):
    """Pengajuan / data usaha milik user.

    Tabel sudah ada di database; index dibuat lewat sql/004_businesses_owner.sql.
    Definisi di sini harus sama.
    """

    __tablename__ = "businesses"
    __table_args__ = (
        CheckConstraint(
            "status <> 'REJECTED' OR reject_reason IS NOT NULL", name="businesses_check"
        ),
        # Aturan "satu usaha per user": paling banyak satu baris PENDING/APPROVED per owner.
        # Dijamin database, jadi dua request bersamaan tidak bisa sama-sama lolos.
        Index(
            "ux_businesses_owner_active",
            "owner_id",
            unique=True,
            postgresql_where=_ACTIVE_WHERE,
            sqlite_where=_ACTIVE_WHERE,
        ),
        Index("ix_businesses_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    # Diisi saat usaha disetujui (menjadi entri wisata, SDD D-07). User tidak mengisinya.
    destination_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("destinations.id"), unique=True
    )
    category_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("categories.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    contact: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[BusinessStatus] = mapped_column(
        Enum(BusinessStatus, name="biz_status"),
        nullable=False,
        default=BusinessStatus.PENDING,
        server_default=BusinessStatus.PENDING.value,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    # Diisi app supaya presisinya sama di Postgres & SQLite (dipakai untuk urutan).
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )

    category: Mapped[Category] = relationship(lazy="joined")
