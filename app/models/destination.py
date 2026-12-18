"""Tabel destinasi wisata dan pendukungnya (SDD 5.2).

Tabel-tabel ini sudah ada di database (dibuat tim). Model di sini harus sama dengan
struktur database; perubahan struktur dilakukan lewat script di folder sql/.
"""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    FetchedValue,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.clock import as_utc, crowd_fresh_since
from app.core.database import Base

# Tipe khusus Postgres; di SQLite (dipakai test) memakai tipe biasa.
JSONType = JSON().with_variant(JSONB(), "postgresql")
TextArray = JSON().with_variant(ARRAY(Text), "postgresql")
TSVectorType = Text().with_variant(TSVECTOR(), "postgresql")

_PUBLISHED_ONLY = text("status = 'PUBLISHED'")


class DataStatus(str, enum.Enum):
    """Data hasil scraping masuk sebagai DRAFT, dicek, lalu PUBLISHED (SDD 5.5)."""

    DRAFT = "DRAFT"
    VERIFIED = "VERIFIED"
    PUBLISHED = "PUBLISHED"  # hanya status ini yang terlihat publik


class CrowdLevel(str, enum.Enum):
    SEPI = "SEPI"
    SEDANG = "SEDANG"
    RAMAI = "RAMAI"


class Category(Base):
    """6 kategori tetap (SDD 1.2): objek wisata, kuliner, akomodasi, transportasi,
    jasa pemandu, kegiatan/layanan wisata."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)


class District(Base):
    """Kecamatan."""

    __tablename__ = "districts"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)


class CrowdStatus(Base):
    """Tingkat keramaian terkini, satu baris per destinasi (SDD 7.3).

    Diisi oleh fitur input pengunjung Pengelola (belum dibuat).
    """

    __tablename__ = "crowd_status"
    __table_args__ = (
        CheckConstraint("current_visitors >= 0", name="crowd_status_current_visitors_check"),
        Index("ix_crowd_status_level", "level"),  # SDD 5.4
    )

    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), primary_key=True
    )
    current_visitors: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    level: Mapped[CrowdLevel] = mapped_column(
        Enum(CrowdLevel, name="crowd_lvl"),
        nullable=False,
        default=CrowdLevel.SEPI,
        server_default=CrowdLevel.SEPI.value,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def is_fresh(self, now: datetime | None = None) -> bool:
        """False kalau tidak diperbarui lebih dari CROWD_STALE_HOURS, atau datanya dari
        hari sebelumnya (keramaian direset pukul 00:00 waktu lokal, SDD 7.3)."""
        return as_utc(self.updated_at) >= crowd_fresh_since(now)


class DestinationPhoto(Base):
    """Foto destinasi. sort_order terkecil = foto sampul (sql/001_destination_photos.sql)."""

    __tablename__ = "destination_photos"
    __table_args__ = (
        UniqueConstraint("destination_id", "url", name="uq_destination_photos_destination_url"),
        CheckConstraint(
            "url LIKE 'http://%' OR url LIKE 'https://%'", name="ck_destination_photos_url_http"
        ),
        Index("ix_destination_photos_destination", "destination_id", "sort_order", "id"),
    )

    # BIGSERIAL di Postgres; INTEGER di SQLite supaya tetap auto-increment saat test.
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False
    )
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    caption: Mapped[str | None] = mapped_column(String(150))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Destination(Base):
    __tablename__ = "destinations"
    __table_args__ = (
        UniqueConstraint("name", "address"),  # SDD 5.3: tolak data ganda
        # --- Index SDD 5.4 ---
        Index("ix_destinations_search_vector", "search_vector", postgresql_using="gin"),
        Index("ix_destinations_facilities", "facilities", postgresql_using="gin"),
        Index(
            "ix_destinations_published_filter",
            "category_id",
            "district_id",
            "price_min",
            postgresql_where=_PUBLISHED_ONLY,
        ),
        Index("ix_destinations_published_updated", "updated_at", postgresql_where=_PUBLISHED_ONLY),
        Index("ix_destinations_published_rating", "avg_rating", postgresql_where=_PUBLISHED_ONLY),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    category_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("categories.id"), nullable=False
    )
    district_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("districts.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(170), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    contact: Mapped[str | None] = mapped_column(String(30))
    open_hours: Mapped[dict | None] = mapped_column(JSONType)
    price_min: Mapped[int | None] = mapped_column(Integer)
    price_max: Mapped[int | None] = mapped_column(Integer)
    facilities: Mapped[list[str] | None] = mapped_column(TextArray, default=list)
    attributes: Mapped[dict | None] = mapped_column(JSONType, default=dict)  # khusus kategori
    capacity: Mapped[int | None] = mapped_column(Integer)  # kosong = keramaian tidak dihitung
    status: Mapped[DataStatus] = mapped_column(
        Enum(DataStatus, name="data_status"),
        nullable=False,
        default=DataStatus.DRAFT,
        server_default=DataStatus.DRAFT.value,
    )
    # Ringkasan rating, dihitung ulang setiap ada rating (lihat rating_service).
    avg_rating: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), default=0)
    rating_count: Mapped[int | None] = mapped_column(Integer, default=0)
    # Skor fuzzy 0-100 (SDD 7.4). 50 = belum ada rating (netral).
    quality_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=50, server_default="50"
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    # Soft delete (SDD 5.3): wisata "dihapus" Admin tetap ada supaya rating & riwayat tidak hilang.
    # Saat dihapus status juga diubah ke DRAFT, jadi semua query publik otomatis menyaringnya.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Kolom GENERATED di Postgres (dibuat database, tidak pernah ditulis aplikasi):
    #   setweight(to_tsvector('indonesian', name), 'A') ||
    #   setweight(to_tsvector('indonesian', description), 'B')        (SDD 5.6)
    # FetchedValue = jangan ikutkan kolom ini di INSERT/UPDATE. deferred = tidak ikut SELECT.
    search_vector: Mapped[str | None] = mapped_column(
        TSVectorType,
        server_default=FetchedValue(),
        server_onupdate=FetchedValue(),
        deferred=True,
    )

    category: Mapped[Category] = relationship(lazy="joined")
    district: Mapped[District] = relationship(lazy="joined")
    crowd: Mapped[CrowdStatus | None] = relationship(lazy="joined", uselist=False, viewonly=True)

    # Foto sampul untuk daftar: subquery "foto dengan sort_order terkecil".
    # deferred: hanya dihitung kalau diminta (query daftar memintanya lewat load_only).
    cover_photo_url: Mapped[str | None] = column_property(
        select(DestinationPhoto.url)
        .where(DestinationPhoto.destination_id == id)
        .order_by(DestinationPhoto.sort_order, DestinationPhoto.id)
        .limit(1)
        .correlate_except(DestinationPhoto)
        .scalar_subquery(),
        deferred=True,
    )
    # Galeri lengkap untuk halaman detail.
    photos: Mapped[list[DestinationPhoto]] = relationship(
        order_by=[DestinationPhoto.sort_order, DestinationPhoto.id], viewonly=True
    )
