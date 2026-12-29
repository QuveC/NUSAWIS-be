import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import invalidate_user_recommendations
from app.core.errors import NotFound
from app.crud import crud_rating
from app.schemas.rating import DestinationRatingSummary, RatingIn, RatingOut, RatingResult, ReviewOut
from app.services.fuzzy_rating import quality_score

DESTINATION_NOT_FOUND = "Destinasi tidak ditemukan"


def rate_destination(
    db: Session, user_id: uuid.UUID, destination_id: uuid.UUID, payload: RatingIn
) -> tuple[RatingResult, bool]:
    try:
        if not crud_rating.lock_published_destination(db, destination_id):
            raise NotFound(DESTINATION_NOT_FOUND)
        is_new = crud_rating.get_by_user(db, user_id, destination_id) is None

        crud_rating.upsert(db, user_id, destination_id, payload.score, payload.comment)
        avg_rating, rating_count = crud_rating.summarize(db, destination_id)
        score = quality_score(float(avg_rating), rating_count)
        crud_rating.save_summary(db, destination_id, avg_rating, rating_count, score)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise NotFound(DESTINATION_NOT_FOUND)
    except Exception:
        db.rollback()
        raise
    invalidate_user_recommendations(user_id)

    rating = crud_rating.get_by_user(db, user_id, destination_id)
    result = RatingResult(
        rating=RatingOut(score=rating.score, comment=rating.comment, created_at=rating.created_at),
        destination=DestinationRatingSummary(
            id=destination_id,
            avg_rating=float(avg_rating),
            rating_count=rating_count,
            quality_score=score,
        ),
    )
    return result, is_new


def public_name(name: str) -> str:
    first, *rest = name.split()
    return f"{first} {rest[-1][0].upper()}." if rest else first


def list_reviews(db: Session, slug: str, viewer_id: uuid.UUID | None, *, page: int, per_page: int) -> dict:
    destination_id = crud_rating.published_id_by_slug(db, slug)
    if destination_id is None:
        raise NotFound(DESTINATION_NOT_FOUND)
    rows = crud_rating.list_reviews(db, destination_id, page=page, per_page=per_page)
    return {
        "data": [
            ReviewOut(
                id=rating.id,
                user_name=public_name(name),
                score=rating.score,
                comment=rating.comment,
                created_at=rating.created_at,
                is_mine=rating.user_id == viewer_id,
            )
            for rating, name in rows
        ],
        "meta": {"page": page, "per_page": per_page, "total": crud_rating.count_reviews(db, destination_id)},
    }


def recompute_all_quality_scores(db: Session) -> int:
    try:
        destination_ids = crud_rating.all_destination_ids(db)
        for destination_id in destination_ids:
            avg_rating, rating_count = crud_rating.summarize(db, destination_id)
            score = quality_score(float(avg_rating), rating_count)
            crud_rating.save_summary(db, destination_id, avg_rating, rating_count, score)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return len(destination_ids)
