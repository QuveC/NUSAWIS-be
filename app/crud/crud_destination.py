"""Query destinasi: daftar, pencarian, filter, urutan, dan detail (SDD 7.1 & 7.2).

Hanya destinasi PUBLISHED yang bisa dilihat publik. Semua nilai dari user masuk ke SQL
lewat bind parameter (query berparameter, SDD 6.3).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from sqlalchemy import Double, Text, and_, case, cast, exists, false, func, literal, literal_column, or_, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session, load_only, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import settings
from app.models.destination import Category, CrowdLevel, CrowdStatus, DataStatus, Destination, District

# Whitelist urutan & pengelompokan (SDD 7.2)
SortOption = Literal["relevance", "name", "price_asc", "price_desc", "rating", "updated"]
GroupOption = Literal["category", "district"]
# fulltext = websearch_to_tsquery pada search_vector; trigram = fallback similarity(name, q)
SearchMode = Literal["fulltext", "trigram"]

# Kolom yang dibutuhkan daftar (DestinationListItem). Kolom besar seperti description tidak diambil.
LIST_COLUMNS = (
    Destination.id,
    Destination.name,
    Destination.slug,
    Destination.address,
    Destination.price_min,
    Destination.price_max,
    Destination.avg_rating,
    Destination.rating_count,
    Destination.cover_photo_url,
)


@dataclass(frozen=True)
class DestinationFilters:
    q: str | None = None  # kata kunci yang sudah dinormalisasi (huruf kecil, rapi)
    category_id: int | None = None
    district_id: int | None = None
    max_price: int | None = None  # 0 = hanya yang gratis
    min_rating: float | None = None
    facilities: tuple[str, ...] = ()  # wajib punya SEMUA fasilitas ini
    crowd_levels: tuple[str, ...] = ()  # salah satu dari level ini


def is_postgres(db: Session) -> bool:
    return db.get_bind().dialect.name == "postgresql"


# ---------------- Kondisi WHERE ----------------


def _search(db: Session, q: str, mode: SearchMode) -> tuple[ColumnElement[bool], ColumnElement]:
    """Return (kondisi cocok, skor relevansi) untuk kata kunci `q`."""
    if is_postgres(db):
        if mode == "trigram":
            similarity = func.similarity(Destination.name, q)
            return similarity > settings.TRIGRAM_THRESHOLD, cast(similarity, Double)
        query = func.websearch_to_tsquery(
            literal_column(f"'{settings.SEARCH_TS_CONFIG}'::regconfig"), q
        )
        rank = cast(func.ts_rank(Destination.search_vector, query), Double)
        return Destination.search_vector.bool_op("@@")(query), rank

    # SQLite (dipakai test) tidak punya full-text search Postgres: cocokkan per kata
    # di nama + deskripsi. Fallback trigram tidak tersedia.
    if mode == "trigram":
        return false(), literal(0.0)
    words = q.split()
    match = and_(
        *[or_(Destination.name.ilike(f"%{w}%"), Destination.description.ilike(f"%{w}%")) for w in words]
    )
    rank = case((Destination.name.ilike(f"%{words[0]}%"), 1.0), else_=0.0)
    return match, rank


def _has_all_facilities(db: Session, facilities: tuple[str, ...]) -> ColumnElement[bool]:
    if is_postgres(db):
        # facilities @> ARRAY[...]  -> memakai GIN index ix_destinations_facilities
        return Destination.facilities.bool_op("@>")(literal(list(facilities), type_=ARRAY(Text)))
    conditions = []  # SQLite: kolom disimpan sebagai JSON array
    for facility in facilities:
        items = func.json_each(Destination.facilities).table_valued("value")
        conditions.append(exists(select(1).select_from(items).where(items.c.value == facility)))
    return and_(*conditions)


def _crowd_in(levels: tuple[str, ...]) -> ColumnElement[bool]:
    """Level keramaian salah satu dari `levels`, dan datanya belum lewat 6 jam (SDD 7.3)."""
    fresh_since = datetime.now(timezone.utc) - timedelta(hours=settings.CROWD_STALE_HOURS)
    return exists().where(
        CrowdStatus.destination_id == Destination.id,
        CrowdStatus.level.in_([CrowdLevel(level) for level in levels]),
        CrowdStatus.updated_at >= fresh_since,
    )


def _conditions(
    db: Session, filters: DestinationFilters, mode: SearchMode
) -> tuple[list[ColumnElement[bool]], ColumnElement | None]:
    """Semua kondisi WHERE + skor relevansi (None kalau tidak ada kata kunci)."""
    conditions = [Destination.status == DataStatus.PUBLISHED]
    if filters.category_id is not None:
        conditions.append(Destination.category_id == filters.category_id)
    if filters.district_id is not None:
        conditions.append(Destination.district_id == filters.district_id)
    if filters.max_price is not None:
        # Harga masuk lewat price_min. Destinasi yang harganya belum diisi tidak ikut.
        conditions.append(Destination.price_min <= filters.max_price)
    if filters.min_rating is not None:
        conditions.append(func.coalesce(Destination.avg_rating, 0) >= filters.min_rating)
    if filters.facilities:
        conditions.append(_has_all_facilities(db, filters.facilities))
    if filters.crowd_levels:
        conditions.append(_crowd_in(filters.crowd_levels))

    rank = None
    if filters.q:
        match, rank = _search(db, filters.q, mode)
        conditions.append(match)
    return conditions, rank


# ---------------- Urutan ----------------


def _order_by(sort: SortOption, group_by: GroupOption | None, rank: ColumnElement | None) -> list:
    """Kolom ORDER BY. `id` selalu paling akhir supaya urutan stabil antar halaman (SDD 7.2)."""
    keys = []
    if group_by == "category":
        keys.append(Category.name.asc())
    elif group_by == "district":
        keys.append(District.name.asc())

    if sort == "relevance" and rank is not None:
        keys += [rank.desc()]
    elif sort == "price_asc":
        keys += [Destination.price_min.asc().nulls_last()]
    elif sort == "price_desc":
        keys += [Destination.price_min.desc().nulls_last()]
    elif sort == "rating":
        keys += [
            func.coalesce(Destination.avg_rating, 0).desc(),
            func.coalesce(Destination.rating_count, 0).desc(),
        ]
    elif sort == "updated":
        keys += [Destination.updated_at.desc()]
    else:  # "name", atau "relevance" tanpa kata kunci
        keys += [Destination.name.asc()]
    return [*keys, Destination.id.asc()]


# ---------------- Query ----------------


def list_destinations(
    db: Session,
    filters: DestinationFilters,
    *,
    sort: SortOption,
    group_by: GroupOption | None,
    page: int,
    per_page: int,
    mode: SearchMode = "fulltext",
) -> list[Destination]:
    conditions, rank = _conditions(db, filters, mode)
    stmt = (
        select(Destination)
        .options(load_only(*LIST_COLUMNS))
        .where(*conditions)
        .order_by(*_order_by(sort, group_by, rank))
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    # Kolom category/district untuk pengelompokan: join eksplisit (relasi lazy="joined"
    # memakai alias sendiri yang tidak bisa dipakai di ORDER BY).
    if group_by == "category":
        stmt = stmt.join(Category, Category.id == Destination.category_id)
    elif group_by == "district":
        stmt = stmt.join(District, District.id == Destination.district_id)
    return list(db.scalars(stmt).unique())


def count_destinations(db: Session, filters: DestinationFilters, mode: SearchMode = "fulltext") -> int:
    conditions, _ = _conditions(db, filters, mode)
    return db.scalar(select(func.count()).select_from(Destination).where(*conditions)) or 0


def get_published_by_slug(db: Session, slug: str) -> Destination | None:
    stmt = (
        select(Destination)
        .options(selectinload(Destination.photos))
        .where(Destination.slug == slug, Destination.status == DataStatus.PUBLISHED)
    )
    return db.scalars(stmt).unique().first()


def is_published(db: Session, destination_id: uuid.UUID) -> bool:
    stmt = select(Destination.id).where(
        Destination.id == destination_id, Destination.status == DataStatus.PUBLISHED
    )
    return db.scalar(stmt) is not None
