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
    SmallInteger,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base
from app.models.destination import Category
from app.models.user import User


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
    """Pengajuan usaha milik user (SDD 5.2). Diverifikasi Pengelola."""

    __tablename__ = "businesses"
    __table_args__ = (
        CheckConstraint(
            "status <> 'REJECTED' OR reject_reason IS NOT NULL", name="businesses_check"
        ),
        # Aturan tim (1 Des 2026): paling banyak satu usaha PENDING/APPROVED per user.
        # Dijaga database, jadi dua request bersamaan tidak bisa sama-sama lolos.
        Index(
            "ux_businesses_owner_active",
            "owner_id",
            unique=True,
            postgresql_where=_ACTIVE_WHERE,
            sqlite_where=_ACTIVE_WHERE,
        ),
        Index("ix_businesses_status_created", "status", "created_at"),  # SDD 5.4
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
    # Untuk tampilan verifikasi (Pengelola / Admin). Dimuat lewat selectinload saat dibutuhkan.
    owner: Mapped[User] = relationship(foreign_keys=[owner_id], viewonly=True)
    reviewer: Mapped[User | None] = relationship(foreign_keys=[reviewed_by], viewonly=True)


class BusinessProduct(Base):
    """Produk / jasa usaha (SDD 5.2). Dikelola Pelaku Usaha."""

    __tablename__ = "business_products"
    __table_args__ = (
        CheckConstraint("price IS NULL OR price >= 0", name="ck_business_products_price"),
        Index("ix_business_products_business", "business_id", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[int | None] = mapped_column(Integer)  # Rupiah, kosong = hubungi penjual
    photo_url: Mapped[str | None] = mapped_column(String(500))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class BusinessPhoto(Base):
    """Foto usaha. sort_order terkecil = foto utama."""

    __tablename__ = "business_photos"
    __table_args__ = (Index("ix_business_photos_business", "business_id", "sort_order", "id"),)

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    caption: Mapped[str | None] = mapped_column(String(150))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
