"""Data mentah untuk rekomendasi (SDD 7.5). Perhitungan skor ada di services/recommendation.py."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only

from app.core.clock import as_utc, crowd_fresh_since
from app.crud.crud_destination import LIST_COLUMNS
from app.models.destination import CrowdStatus, DataStatus, Destination
from app.models.favorite import Favorite
from app.models.rating import Rating
from app.services.recommendation import (
    FAVORITE_WEIGHT,
    GOOD_RATING,
    GOOD_RATING_WEIGHT,
    Candidate,
    Interaction,
)


def load_candidates(db: Session) -> list[Candidate]:
    """Semua destinasi PUBLISHED + jumlah favorit + keramaian (yang masih segar, SDD 7.3)."""
    favorite_counts = (
        select(Favorite.destination_id, func.count().label("n"))
        .group_by(Favorite.destination_id)
        .subquery()
    )
    stmt = (
        select(
            Destination.id,
            Destination.category_id,
            Destination.facilities,
            Destination.quality_score,
            Destination.rating_count,
            CrowdStatus.level,
            CrowdStatus.updated_at,
            func.coalesce(favorite_counts.c.n, 0),
        )
        .outerjoin(CrowdStatus, CrowdStatus.destination_id == Destination.id)
        .outerjoin(favorite_counts, favorite_counts.c.destination_id == Destination.id)
        .where(Destination.status == DataStatus.PUBLISHED)
    )
    fresh_since = crowd_fresh_since()
    candidates = []
    for dest_id, category_id, facilities, quality, rating_count, level, updated_at, favs in db.execute(stmt):
        fresh = level is not None and updated_at is not None and as_utc(updated_at) >= fresh_since
        candidates.append(
            Candidate(
                id=str(dest_id),
                category_id=category_id,
                facilities=frozenset(facilities or ()),
                quality_score=float(quality if quality is not None else 50),
                rating_count=rating_count or 0,
                crowd_level=level.value if fresh else None,
                favorite_count=int(favs),
            )
        )
    return candidates


def load_interactions(db: Session, user_id: uuid.UUID) -> tuple[list[Interaction], int, set[str]]:
    """(interaksi untuk profil, jumlah interaksi n, id wisata yang sudah dirating)."""
    favorites = db.execute(
        select(Destination.category_id, Destination.facilities)
        .join(Favorite, Favorite.destination_id == Destination.id)
        .where(Favorite.user_id == user_id)
    ).all()
    ratings = db.execute(
        select(Rating.destination_id, Rating.score, Destination.category_id, Destination.facilities)
        .join(Destination, Destination.id == Rating.destination_id)
        .where(Rating.user_id == user_id)
    ).all()

    interactions = [
        Interaction(category_id, frozenset(facilities or ()), weight=FAVORITE_WEIGHT) for category_id, facilities in favorites
    ]
    interactions += [
        Interaction(category_id, frozenset(facilities or ()), weight=GOOD_RATING_WEIGHT if score >= GOOD_RATING else 0)
        for _, score, category_id, facilities in ratings
    ]
    rated_ids = {str(destination_id) for destination_id, *_ in ratings}
    return interactions, len(favorites) + len(ratings), rated_ids


def load_profile_destinations(db: Session, user_id: uuid.UUID) -> tuple[list[Destination], list[tuple[Destination, int]]]:
    """(wisata favorit, [(wisata, bintang)]) milik user, urut nama."""
    columns = load_only(Destination.id, Destination.name, Destination.slug)
    favorites = db.scalars(
        select(Destination)
        .options(columns)
        .join(Favorite, Favorite.destination_id == Destination.id)
        .where(Favorite.user_id == user_id)
        .order_by(Destination.name, Destination.id)
    ).unique()
    ratings = db.execute(
        select(Destination, Rating.score)
        .options(columns)
        .join(Rating, Rating.destination_id == Destination.id)
        .where(Rating.user_id == user_id)
        .order_by(Destination.name, Destination.id)
    ).unique()
    return list(favorites), [(destination, score) for destination, score in ratings]


def load_list_items(db: Session, destination_ids: list[uuid.UUID]) -> dict[uuid.UUID, Destination]:
    """Data kartu wisata (sama dengan daftar destinasi) untuk id terpilih."""
    if not destination_ids:
        return {}
    stmt = (
        select(Destination)
        .options(load_only(*LIST_COLUMNS))
        .where(Destination.id.in_(destination_ids), Destination.status == DataStatus.PUBLISHED)
    )
    return {d.id: d for d in db.scalars(stmt).unique()}
