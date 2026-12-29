"""Itinerary cerdas: dibuat otomatis dari budget + rekomendasi + kesukaan user, lalu bisa
diacak ulang (semua atau satu jadwal) sampai user suka. Jadwal tetap bisa ditambah manual.

Skor kandidat memakai sistem rekomendasi yang sama dengan GET /recommendations (SDD 7.5-7.6):
kualitas fuzzy, preferensi dari favorit & rating >= 4, keramaian, popularitas, dan campuran
personal/global untuk user dengan sedikit interaksi. Penyusunan jadwal ada di
itinerary_planner.py (fungsi murni).
"""

import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.clock import local_today, utc_now
from app.core.config import settings
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.crud import crud_itinerary, crud_recommendation
from app.models.destination import Category, District
from app.models.itinerary import Itinerary, ItineraryItem
from app.schemas.itinerary import (
    ItemReroll,
    ItineraryGenerate,
    ItineraryRegenerate,
    SmartItineraryResult,
)
from app.services import itinerary_service
from app.services.itinerary_planner import (
    PACE_STOPS,
    PlanCandidate,
    PlannedStop,
    PlanRequest,
    as_planned,
    date_range,
    plan_itinerary,
    reroll_stop,
)
from app.services.itinerary_rules import default_cost
from app.services.recommendation import (
    build_profile,
    final_score,
    popularity,
    quality,
)

NOT_FOUND = itinerary_service.NOT_FOUND


# ---------------- Kandidat dari sistem rekomendasi ----------------


def load_plan_candidates(db: Session, user_id: uuid.UUID) -> list[PlanCandidate]:
    rows, interactions, rated_ids = crud_recommendation.load_interactions(db, user_id)
    profile = build_profile(rows, interaction_count=interactions, rated_ids=rated_ids)
    base = crud_recommendation.load_candidates(db)
    extras = crud_itinerary.load_destination_extras(db)
    max_favorites = max((c.favorite_count for c in base), default=0)
    candidates = []
    for c in base:
        extra = extras.get(c.id)
        if extra is None:
            continue
        name, category_slug, district_id, price_min, price_max, open_hours = extra
        score = final_score(c, profile, max_favorites)
        if c.id in profile.rated_ids:
            score -= 0.1  # sudah pernah dikunjungi: tetap boleh, tapi utamakan yang baru
        candidates.append(
            PlanCandidate(
                id=c.id,
                name=name,
                category_id=c.category_id,
                category_slug=category_slug,
                district_id=district_id,
                cost=default_cost(price_min, price_max),
                open_hours=open_hours,
                score=score,
                quality=quality(c),
                crowd_level=c.crowd_level,
                popularity=popularity(c.favorite_count, max_favorites),
                liked_category=profile.category_weights.get(c.category_id, 0) >= 0.5,
            )
        )
    return candidates


def _check_preferences(db: Session, category_ids: list[int], district_ids: list[int]) -> None:
    errors = {}
    missing_categories = [i for i in category_ids if db.get(Category, i) is None]
    if missing_categories:
        errors["category_ids"] = f"Kategori tidak ditemukan: {', '.join(map(str, missing_categories))}"
    missing_districts = [i for i in district_ids if db.get(District, i) is None]
    if missing_districts:
        errors["district_ids"] = f"Kecamatan tidak ditemukan: {', '.join(map(str, missing_districts))}"
    if errors:
        raise ValidationFailed(errors)


def _request(itinerary: Itinerary, preferences: dict, **extra) -> PlanRequest:
    budget = itinerary.budget_limit
    return PlanRequest(
        dates=date_range(itinerary.start_date, itinerary.end_date),
        stops_per_day=PACE_STOPS[preferences.get("pace", "SEDANG")],
        budget_per_person=None if budget is None else budget // max(itinerary.num_people, 1),
        preferred_categories=frozenset(preferences.get("category_ids") or ()),
        preferred_districts=frozenset(preferences.get("district_ids") or ()),
        **extra,
    )


def _rows(itinerary: Itinerary, stops: list[PlannedStop], start_order: int = 0) -> list[ItineraryItem]:
    return [
        ItineraryItem(
            itinerary_id=itinerary.id,
            destination_id=uuid.UUID(stop.destination_id),
            day_no=stop.day_no,
            start_time=stop.start,
            end_time=stop.end,
            est_cost=stop.cost,
            sort_order=start_order + i,
            source="AUTO",
            reason=stop.reason,
        )
        for i, stop in enumerate(stops)
    ]


def _sorted_rows(rows: list[ItineraryItem]) -> list[ItineraryItem]:
    """Urutkan per hari lalu jam, dan nomori ulang sort_order."""
    rows = sorted(rows, key=lambda r: (r.day_no, r.start_time is None, r.start_time or 0, r.sort_order))
    for order, row in enumerate(rows):
        row.sort_order = order
    return rows


def _result(db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, notes: list[str]) -> SmartItineraryResult:
    detail = itinerary_service.get_detail(db, user_id, itinerary_id)
    return SmartItineraryResult(**detail.model_dump(), notes=notes)


# ---------------- Buat otomatis ----------------


def generate(db: Session, user_id: uuid.UUID, payload: ItineraryGenerate) -> SmartItineraryResult:
    if payload.start_date < local_today():
        raise ValidationFailed({"start_date": itinerary_service.PAST_DATE})
    _check_preferences(db, payload.category_ids, payload.district_ids)
    preferences = payload.model_dump(include={"pace", "category_ids", "district_ids"})
    candidates = load_plan_candidates(db, user_id)

    def action():
        if crud_itinerary.count_by_user(db, user_id) >= settings.ITINERARY_MAX_PER_USER:
            raise Conflict(f"Maksimal {settings.ITINERARY_MAX_PER_USER} itinerary per akun")
        days = (payload.end_date - payload.start_date).days + 1
        itinerary = Itinerary(
            user_id=user_id,
            title=payload.title or f"Liburan {days} hari",
            start_date=payload.start_date,
            end_date=payload.end_date,
            num_people=payload.num_people,
            budget_limit=payload.budget_limit,
            preferences=preferences,
        )
        db.add(itinerary)
        db.flush()
        plan = plan_itinerary(candidates, _request(itinerary, preferences, seed=payload.seed))
        itinerary_service.save_rows(db, itinerary, _sorted_rows(_rows(itinerary, plan.stops)))
        return itinerary.id, plan.notes

    itinerary_id, notes = itinerary_service._run(db, action)
    return _result(db, user_id, itinerary_id, notes)


# ---------------- Acak ulang semua ----------------


def regenerate(
    db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, payload: ItineraryRegenerate
) -> SmartItineraryResult:
    """Ganti jadwal AUTO dengan susunan baru. Jadwal manual (dan keep_item_ids) dipertahankan;
    wisata dari susunan sebelumnya dihindari supaya hasilnya benar-benar berbeda."""
    candidates = load_plan_candidates(db, user_id)

    def action():
        if crud_itinerary.get_owned(db, user_id, itinerary_id, lock=True) is None:
            raise NotFound(NOT_FOUND)
        itinerary = crud_itinerary.get_owned_with_items(db, user_id, itinerary_id)
        preferences = dict(itinerary.preferences or {"pace": "SEDANG", "category_ids": [], "district_ids": []})
        for field in ("pace", "category_ids", "district_ids"):
            value = getattr(payload, field)
            if value is not None:
                preferences[field] = value
        _check_preferences(db, preferences.get("category_ids") or [], preferences.get("district_ids") or [])
        unknown = set(payload.keep_item_ids) - {item.id for item in itinerary.items}
        if unknown:
            raise ValidationFailed({"keep_item_ids": "Jadwal tidak ditemukan di itinerary ini"})

        kept_rows, avoid = [], set()
        for item in itinerary.items:
            keep = item.id in payload.keep_item_ids or (payload.keep_manual and item.source != "AUTO")
            if keep:
                kept_rows.append(item)
            else:
                avoid.add(str(item.destination_id))
        fixed = [
            as_planned(r.day_no, r.start_time, r.end_time, str(r.destination_id), r.est_cost) for r in kept_rows
        ]
        plan = plan_itinerary(
            candidates, _request(itinerary, preferences, fixed=fixed, avoid=frozenset(avoid), seed=payload.seed)
        )
        kept_copies = [
            ItineraryItem(
                itinerary_id=itinerary.id,
                destination_id=r.destination_id,
                day_no=r.day_no,
                start_time=r.start_time,
                end_time=r.end_time,
                est_cost=r.est_cost,
                sort_order=r.sort_order,
                note=r.note,
                source=r.source,
                reason=r.reason,
            )
            for r in kept_rows
        ]
        itinerary.preferences = preferences
        rows = _sorted_rows(kept_copies + _rows(itinerary, plan.stops, start_order=len(kept_copies)))
        itinerary_service.save_rows(db, itinerary, rows)
        return plan.notes

    notes = itinerary_service._run(db, action)
    return _result(db, user_id, itinerary_id, notes)


# ---------------- Ganti satu jadwal ----------------


def reroll_item(
    db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, item_id: uuid.UUID, payload: ItemReroll
) -> SmartItineraryResult:
    """Ganti satu jadwal dengan wisata lain: jam mulai sama, tidak bentrok, tetap di budget."""
    candidates = load_plan_candidates(db, user_id)

    def action():
        if crud_itinerary.get_owned(db, user_id, itinerary_id, lock=True) is None:
            raise NotFound(NOT_FOUND)
        itinerary = crud_itinerary.get_owned_with_items(db, user_id, itinerary_id)
        target_row = next((item for item in itinerary.items if item.id == item_id), None)
        if target_row is None:
            raise NotFound("Jadwal tidak ditemukan")
        preferences = itinerary.preferences or {}
        others = [
            as_planned(r.day_no, r.start_time, r.end_time, str(r.destination_id), r.est_cost)
            for r in itinerary.items
            if r.id != item_id
        ]
        target = as_planned(
            target_row.day_no, target_row.start_time, target_row.end_time, str(target_row.destination_id), target_row.est_cost
        )
        day = itinerary.start_date + timedelta(days=target_row.day_no - 1)
        exclude = {str(r.destination_id) for r in itinerary.items}
        new_stop = reroll_stop(
            candidates,
            _request(itinerary, preferences, seed=payload.seed),
            target=target,
            day=day,
            other_stops=others,
            exclude=exclude,
        )
        if new_stop is None:
            raise Conflict("Tidak ada wisata lain yang cocok untuk jam dan budget ini")
        target_row.destination_id = uuid.UUID(new_stop.destination_id)
        target_row.start_time, target_row.end_time = new_stop.start, new_stop.end
        target_row.est_cost = new_stop.cost
        target_row.source = "AUTO"
        target_row.reason = new_stop.reason
        target_row.note = None
        db.flush()
        itinerary_service._recompute_budget(db, itinerary)
        itinerary.updated_at = utc_now()
        db.flush()

    itinerary_service._run(db, action)
    return _result(db, user_id, itinerary_id, [])
