"""Itinerary & estimasi budget (SDD 7.7, 8.2). Khusus User, hanya itinerary miliknya.

Endpoint SDD: POST /itineraries, PATCH /itineraries/:id/items, GET /itineraries/:id/budget.
Ditambah GET daftar/detail, PATCH data perjalanan, dan DELETE supaya bisa dipakai frontend.

- Jadwal disimpan utuh lewat PATCH /items (daftar lama diganti seluruhnya, satu transaksi).
- estimated_budget = jumlah est_cost x num_people, dihitung ulang setiap jadwal atau
  jumlah orang berubah.
- Itinerary milik orang lain dijawab 404 supaya keberadaannya tidak bocor (SDD 9.2).
"""

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.clock import local_today
from app.core.config import settings
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.crud import crud_itinerary
from app.models.destination import CrowdLevel, DataStatus
from app.models.itinerary import Itinerary, ItineraryItem
from app.schemas.itinerary import (
    ItemWarning,
    ItineraryBudget,
    ItineraryCreate,
    ItineraryDestination,
    ItineraryDetail,
    ItineraryItemOut,
    ItineraryItemIn,
    ItineraryItemsIn,
    ItinerarySave,
    ItinerarySummary,
    ItineraryUpdate,
    check_date_range,
)
from app.services.itinerary_rules import (
    CostLine,
    Slot,
    budget_status,
    default_cost,
    find_conflicts,
    is_outside_open_hours,
    summarize_budget,
)

NOT_FOUND = "Itinerary tidak ditemukan"
PAST_DATE = "Tanggal mulai tidak boleh sebelum hari ini"


def _owned(db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, *, lock: bool = False) -> Itinerary:
    itinerary = crud_itinerary.get_owned(db, user_id, itinerary_id, lock=lock)
    if itinerary is None:
        raise NotFound(NOT_FOUND)
    return itinerary


def _hhmm(value) -> str:
    return value.strftime("%H:%M")


# ---------------- Bentuk respons ----------------


def _summary(itinerary: Itinerary, item_count: int) -> dict:
    return {
        "id": itinerary.id,
        "title": itinerary.title,
        "start_date": itinerary.start_date,
        "end_date": itinerary.end_date,
        "num_days": itinerary.num_days,
        "num_people": itinerary.num_people,
        "budget_limit": itinerary.budget_limit,
        "estimated_budget": itinerary.estimated_budget,
        "budget_status": budget_status(itinerary.estimated_budget, itinerary.budget_limit),
        "item_count": item_count,
        "created_at": itinerary.created_at,
        "updated_at": itinerary.updated_at,
    }


def _warnings(item: ItineraryItem, day: date) -> list[ItemWarning]:
    destination = item.destination
    warnings: list[ItemWarning] = []
    if destination.status != DataStatus.PUBLISHED:
        warnings.append(ItemWarning(code="UNAVAILABLE", message="Wisata ini sudah tidak tersedia"))
    if is_outside_open_hours(destination.open_hours, day, item.start_time, item.end_time):
        warnings.append(
            ItemWarning(code="OUTSIDE_OPEN_HOURS", message="Jadwal di luar jam buka wisata")
        )
    crowd = destination.crowd
    if crowd is not None and crowd.is_fresh() and crowd.level == CrowdLevel.RAMAI:
        warnings.append(ItemWarning(code="CROWDED", message="Wisata ini sedang RAMAI"))
    return warnings


def _detail(itinerary: Itinerary) -> ItineraryDetail:
    items = []
    for item in itinerary.items:
        day = itinerary.start_date + timedelta(days=item.day_no - 1)
        items.append(
            ItineraryItemOut(
                id=item.id,
                day_no=item.day_no,
                date=day,
                start_time=item.start_time,
                end_time=item.end_time,
                est_cost=item.est_cost,
                note=item.note,
                source=item.source or "MANUAL",
                reason=item.reason,
                destination=ItineraryDestination.model_validate(item.destination),
                warnings=_warnings(item, day),
            )
        )
    return ItineraryDetail(**_summary(itinerary, len(items)), preferences=itinerary.preferences, items=items)


def _load_detail(db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID) -> ItineraryDetail:
    itinerary = crud_itinerary.get_owned_with_items(db, user_id, itinerary_id)
    if itinerary is None:
        raise NotFound(NOT_FOUND)
    return _detail(itinerary)


def _recompute_budget(db: Session, itinerary: Itinerary) -> None:
    itinerary.estimated_budget = crud_itinerary.cost_sum(db, itinerary.id) * itinerary.num_people


def _run(db: Session, action):
    """Jalankan `action` dalam transaksi: commit kalau berhasil, rollback kalau error."""
    try:
        result = action()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


# ---------------- Itinerary ----------------


def create(db: Session, user_id: uuid.UUID, payload: ItineraryCreate) -> ItineraryDetail:
    if payload.start_date < local_today():
        raise ValidationFailed({"start_date": PAST_DATE})

    def action():
        if crud_itinerary.count_by_user(db, user_id) >= settings.ITINERARY_MAX_PER_USER:
            raise Conflict(f"Maksimal {settings.ITINERARY_MAX_PER_USER} itinerary per akun")
        itinerary = Itinerary(user_id=user_id, **payload.model_dump())
        db.add(itinerary)
        db.flush()
        return itinerary.id

    itinerary_id = _run(db, action)
    return _load_detail(db, user_id, itinerary_id)


def list_mine(db: Session, user_id: uuid.UUID, *, page: int, per_page: int) -> dict:
    total = crud_itinerary.count_by_user(db, user_id)
    rows = []
    if total > (page - 1) * per_page:
        rows = crud_itinerary.list_by_user(db, user_id, page=page, per_page=per_page)
    return {
        "data": [ItinerarySummary(**_summary(it, count)) for it, count in rows],
        "meta": {"page": page, "per_page": per_page, "total": total},
    }


def get_detail(db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID) -> ItineraryDetail:
    return _load_detail(db, user_id, itinerary_id)


def update(
    db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, payload: ItineraryUpdate
) -> ItineraryDetail:
    changes = payload.model_dump(exclude_unset=True)

    def action():
        itinerary = _owned(db, user_id, itinerary_id, lock=True)
        start = changes.get("start_date", itinerary.start_date)
        end = changes.get("end_date", itinerary.end_date)
        try:
            check_date_range(start, end)
        except ValueError as exc:
            raise ValidationFailed({"end_date": str(exc)})
        if "start_date" in changes and start != itinerary.start_date and start < local_today():
            raise ValidationFailed({"start_date": PAST_DATE})
        last_day = crud_itinerary.max_day_no(db, itinerary.id)
        num_days = (end - start).days + 1
        if last_day > num_days:
            raise ValidationFailed(
                {"end_date": f"Masih ada jadwal di hari ke-{last_day}. Hapus atau pindahkan dulu"}
            )

        for field, value in changes.items():
            setattr(itinerary, field, value)
        if "num_people" in changes:
            _recompute_budget(db, itinerary)
        db.flush()

    _run(db, action)
    return _load_detail(db, user_id, itinerary_id)


def delete(db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID) -> None:
    def action():
        crud_itinerary.delete_itinerary(db, _owned(db, user_id, itinerary_id, lock=True))

    _run(db, action)


# ---------------- Jadwal ----------------


def build_item_rows(db: Session, itinerary: Itinerary, items: list[ItineraryItemIn]) -> list[ItineraryItem]:
    """Validasi seluruh jadwal untuk `itinerary` (tanggal saat ini) lalu buat barisnya.
    Satu item salah -> 422 dengan details per item, tidak ada yang disimpan."""
    num_days = itinerary.num_days
    errors: dict[str, str] = {}

    for i, item in enumerate(items):
        if item.day_no > num_days:
            errors[f"items.{i}.day_no"] = f"Hari ke-{item.day_no} di luar rentang perjalanan (1-{num_days})"

    prices = crud_itinerary.destinations_for_items(
        db,
        {item.destination_id for item in items},
        also_allowed=crud_itinerary.destination_ids_in(db, itinerary.id),
    )
    for i, item in enumerate(items):
        if item.destination_id not in prices:
            errors.setdefault(f"items.{i}.destination_id", "Destinasi tidak ditemukan")

    slots = [Slot(item.day_no, item.start_time, item.end_time) for item in items]
    for i, j in find_conflicts(slots).items():
        other = items[j]
        errors.setdefault(
            f"items.{i}.start_time",
            f"Bentrok dengan jadwal lain di hari ke-{other.day_no} "
            f"({_hhmm(other.start_time)}-{_hhmm(other.end_time)})",
        )

    if errors:
        raise ValidationFailed(errors)

    rows = []
    for order, item in enumerate(items):
        cost = item.est_cost
        if cost is None:
            cost = default_cost(*prices[item.destination_id])
        rows.append(
            ItineraryItem(
                itinerary_id=itinerary.id,
                destination_id=item.destination_id,
                day_no=item.day_no,
                start_time=item.start_time,
                end_time=item.end_time,
                est_cost=cost,
                sort_order=order,
                note=item.note,
                source=item.source,
                reason=item.reason if item.source == "AUTO" else None,
            )
        )
    return rows


def save_rows(db: Session, itinerary: Itinerary, rows: list[ItineraryItem]) -> None:
    crud_itinerary.replace_items(db, itinerary.id, rows)
    _recompute_budget(db, itinerary)
    itinerary.updated_at = datetime.now(timezone.utc)
    db.flush()


def replace_items(
    db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, payload: ItineraryItemsIn
) -> ItineraryDetail:
    """Ganti seluruh jadwal. Semua item divalidasi dulu; satu saja salah -> tidak ada yang disimpan."""

    def action():
        itinerary = _owned(db, user_id, itinerary_id, lock=True)
        save_rows(db, itinerary, build_item_rows(db, itinerary, payload.items))

    _run(db, action)
    return _load_detail(db, user_id, itinerary_id)


def save_full(
    db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, payload: ItinerarySave
) -> ItineraryDetail:
    """Simpan data perjalanan + seluruh jadwal sekaligus (satu transaksi). Dipakai builder
    frontend: tidak ada keadaan setengah tersimpan kalau salah satu bagian ditolak."""

    def action():
        itinerary = _owned(db, user_id, itinerary_id, lock=True)
        if payload.start_date != itinerary.start_date and payload.start_date < local_today():
            raise ValidationFailed({"start_date": PAST_DATE})
        itinerary.title = payload.title
        itinerary.start_date = payload.start_date
        itinerary.end_date = payload.end_date
        itinerary.num_people = payload.num_people
        itinerary.budget_limit = payload.budget_limit
        save_rows(db, itinerary, build_item_rows(db, itinerary, payload.items))

    _run(db, action)
    return _load_detail(db, user_id, itinerary_id)


# ---------------- Budget ----------------


def get_budget(db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID) -> ItineraryBudget:
    itinerary = crud_itinerary.get_owned_with_items(db, user_id, itinerary_id)
    if itinerary is None:
        raise NotFound(NOT_FOUND)
    summary = summarize_budget(
        [CostLine(item.day_no, item.est_cost) for item in itinerary.items],
        num_people=itinerary.num_people,
        num_days=itinerary.num_days,
        budget_limit=itinerary.budget_limit,
    )
    for day in summary["days"]:
        day["date"] = itinerary.start_date + timedelta(days=day["day_no"] - 1)
    return ItineraryBudget(
        itinerary_id=itinerary.id,
        num_people=itinerary.num_people,
        budget_limit=itinerary.budget_limit,
        **summary,
    )
