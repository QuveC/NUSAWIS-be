import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Double, Text, and_, case, cast, exists, false, func, literal, literal_column, or_, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session, load_only, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.clock import crowd_fresh_since
from app.core.config import settings
from app.models.destination import Category, CrowdLevel, CrowdStatus, DataStatus, Destination, District

SortOption = Literal["relevance", "name", "price_asc", "price_desc", "rating", "updated"]
GroupOption = Literal["category", "district"]
SearchMode = Literal["fulltext", "trigram"]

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
    q: str | None = None
    category_id: int | None = None
    district_id: int | None = None
    max_price: int | None = None
    min_rating: float | None = None
    facilities: tuple[str, ...] = ()
    crowd_levels: tuple[str, ...] = ()


def is_postgres(db: Session) -> bool:
    return db.get_bind().dialect.name == "postgresql"


# ---------------- Kondisi WHERE ----------------


def _search(db: Session, q: str, mode: SearchMode) -> tuple[ColumnElement[bool], ColumnElement]:
    if is_postgres(db):
        if mode == "trigram":
            similarity = cast(func.similarity(Destination.name, q), Double)
            word_similarity = cast(func.word_similarity(q, Destination.name), Double)
            match = or_(
                similarity > settings.TRIGRAM_THRESHOLD,
                word_similarity >= settings.TRIGRAM_WORD_THRESHOLD,
            )
            return match, similarity + word_similarity
        query = func.websearch_to_tsquery(
            literal_column(f"'{settings.SEARCH_TS_CONFIG}'::regconfig"), q
        )
        rank = cast(func.ts_rank(Destination.search_vector, query), Double)
        return Destination.search_vector.bool_op("@@")(query), rank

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
        return Destination.facilities.bool_op("@>")(literal(list(facilities), type_=ARRAY(Text)))
    conditions = []
    for facility in facilities:
        items = func.json_each(Destination.facilities).table_valued("value")
        conditions.append(exists(select(1).select_from(items).where(items.c.value == facility)))
    return and_(*conditions)


def _crowd_in(levels: tuple[str, ...]) -> ColumnElement[bool]:
    fresh_since = crowd_fresh_since()
    return exists().where(
        CrowdStatus.destination_id == Destination.id,
        CrowdStatus.level.in_([CrowdLevel(level) for level in levels]),
        CrowdStatus.updated_at >= fresh_since,
    )


def _conditions(
    db: Session, filters: DestinationFilters, mode: SearchMode
) -> tuple[list[ColumnElement[bool]], ColumnElement | None]:
    conditions = [Destination.status == DataStatus.PUBLISHED]
    if filters.category_id is not None:
        conditions.append(Destination.category_id == filters.category_id)
    if filters.district_id is not None:
        conditions.append(Destination.district_id == filters.district_id)
    if filters.max_price is not None:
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
        keys += [func.coalesce(Destination.price_max, Destination.price_min).desc().nulls_last()]
    elif sort == "rating":
        keys += [
            func.coalesce(Destination.avg_rating, 0).desc(),
            func.coalesce(Destination.rating_count, 0).desc(),
        ]
    elif sort == "updated":
        keys += [Destination.updated_at.desc()]
    else:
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
