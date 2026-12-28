"""Rekomendasi wisata (SDD 7.5, 7.6, 8.2: GET /recommendations).

- Tamu, Pengelola, Admin, atau User tanpa interaksi: rekomendasi global.
- User dengan favorit / rating: campuran personal & global, a = min(1, n/5).
- Hasil di-cache di Redis 10 menit: per user, atau satu cache global. Cache user dihapus
  saat rating atau favoritnya berubah (lihat rating_service & favorite_service).
"""

import uuid

from sqlalchemy.orm import Session

from app.core.cache import cache_get_or_load, reco_global_cache_key, reco_user_cache_key
from app.core.config import settings
from app.crud import crud_recommendation
from app.models.destination import Destination
from app.models.user import UserRole
from app.schemas.destination import CategoryOut, DestinationListItem, DistrictOut
from app.schemas.user import UserOut
from app.services.recommendation import build_profile, personal_weight, rank


def _profile_item(destination: Destination) -> dict:
    return {
        "slug": destination.slug,
        "name": destination.name,
        "category": CategoryOut.model_validate(destination.category).model_dump(),
        "district": DistrictOut.model_validate(destination.district).model_dump(),
    }


def _profile(db: Session, user_id: uuid.UUID) -> dict:
    favorites, ratings = crud_recommendation.load_profile_destinations(db, user_id)
    return {
        "favorites": [_profile_item(d) for d in favorites],
        "ratings": [_profile_item(d) | {"score": score} for d, score in ratings],
    }


def _build(db: Session, user_id: uuid.UUID | None) -> dict:
    """Hitung rekomendasi (maks. RECO_MAX_LIMIT) dalam bentuk siap-JSON."""
    profile = None
    interactions = 0
    if user_id is not None:
        rows, interactions, rated_ids = crud_recommendation.load_interactions(db, user_id)
        profile = build_profile(rows, interaction_count=interactions, rated_ids=rated_ids)

    ranked = rank(crud_recommendation.load_candidates(db), profile, settings.RECO_MAX_LIMIT)
    ids = [uuid.UUID(r.candidate.id) for r in ranked]
    destinations = crud_recommendation.load_list_items(db, ids)

    data = []
    for r in ranked:
        destination = destinations.get(uuid.UUID(r.candidate.id))
        if destination is None:  # ditarik di antara dua query
            continue
        item = DestinationListItem.model_validate(destination).model_dump(mode="json")
        item["score"] = round(r.score, 4)
        item["quality_score"] = round(r.candidate.quality_score, 2)
        data.append(item)

    a = personal_weight(interactions)
    return {
        "data": data,
        "meta": {
            "mode": "personal" if a > 0 else "global",
            "interactions": interactions,
            "personal_weight": round(a, 2),
        },
        "profile": _profile(db, user_id) if user_id is not None else None,
    }


def get_recommendations(db: Session, user: UserOut | None, limit: int) -> dict:
    personal = user is not None and user.role == UserRole.USER  # SDD 9.1
    if personal:
        key, user_id = reco_user_cache_key(user.id), user.id
    else:
        key, user_id = reco_global_cache_key(), None

    result = cache_get_or_load(key, lambda: _build(db, user_id), ttl=settings.RECO_CACHE_TTL_SECONDS)
    data = result["data"][:limit]
    return {"data": data, "meta": {**result["meta"], "total": len(data)}, "profile": result["profile"]}
