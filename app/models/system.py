"""Tabel pendukung (SDD 4.1 stats & audit, 6.1 data dasar). Struktur: sql/008_admin_stats.sql."""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import JSON, BigInteger, Date, DateTime, ForeignKey, Index, Integer, SmallInteger, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")
BigId = BigInteger().with_variant(Integer, "sqlite")  # BIGSERIAL; INTEGER di SQLite (test)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Facility(Base):
    """Daftar fasilitas baku (data dasar) untuk pilihan di form. Kolom destinations.facilities
    tetap teks bebas supaya data hasil scraping tidak ditolak."""

    __tablename__ = "facilities"

    id: Mapped[int] = mapped_column(SmallInteger().with_variant(Integer, "sqlite"), primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)


class SystemSetting(Base):
    """Pengaturan yang bisa diubah Admin tanpa deploy ulang, mis. ambang keramaian."""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONType, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class AuditLog(Base):
    """Riwayat perubahan data oleh Admin, Pengelola, dan Pelaku Usaha (SDD 4.1 audit)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_entity", "entity_type", "entity_id", "created_at"),  # SDD 5.4
        Index("ix_audit_logs_actor", "actor_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    diff: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )


class SearchLog(Base):
    """Pencarian publik, anonim: tanpa user_id dan IP (SDD 5.5, UU PDP)."""

    __tablename__ = "search_logs"
    __table_args__ = (Index("ix_search_logs_day", "day"), Index("ix_search_logs_keyword_day", "keyword", "day"))

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    keyword: Mapped[str | None] = mapped_column(String(100))
    filters: Mapped[dict | None] = mapped_column(JSONType)
    result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    day: Mapped[date] = mapped_column(Date, nullable=False)  # tanggal lokal (WIB), untuk agregat harian
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class VisitLog(Base):
    """Kunjungan halaman detail wisata, anonim (SDD 5.5)."""

    __tablename__ = "visit_logs"
    __table_args__ = (Index("ix_visit_logs_destination_day", "destination_id", "day"), Index("ix_visit_logs_day", "day"))

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False
    )
    day: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
