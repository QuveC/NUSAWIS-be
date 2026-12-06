"""Fitur Pengelola (SDD 2, 6.1, 7.3, 8.2): input pengunjung, keramaian, statistik,
dashboard, dan update info wisata.

Otorisasi dua lapis (SDD 9.2): role dicek di endpoint (Pengelola / Admin), kepemilikan dicek
di sini. Pengelola hanya bisa ke wisata yang ditugaskan kepadanya (tabel destination_managers);
Admin ke semua wisata. Wisata yang bukan miliknya dijawab 404 supaya keberadaannya tidak bocor.
"""

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import RECO_CACHE_NAMESPACE, invalidate_namespace
from app.core.clock import as_utc, day_start_utc, local_today, local_tz, utc_now
from app.core.config import settings
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.crud import crud_business, crud_operations
from app.models.business import BusinessStatus
from app.models.destination import Category, DataStatus, Destination, District
from app.models.user import UserRole
from app.schemas.destination import DestinationDetail
from app.schemas.pengelola import (
    CrowdLevelCount,
    CrowdNow,
    DashboardStats,
    ADMIN_ONLY_FIELDS,
    DestinationUpdate,
    ManagedDestinationDetail,
    ManagedDestinationItem,
    Recorder,
    VisitorDay,
    VisitorLogIn,
    VisitorLogOut,
    VisitorLogResult,
    VisitorStats,
)
from app.schemas.user import UserOut
from app.services import audit
from app.services.crowd_rules import (
    Thresholds,
    TooManyOut,
    apply_visit,
    crowd_level,
    crowd_ratio,
    current_visitors,
)
from app.services.settings_service import get_crowd_thresholds
from app.services.destination_service import SEARCH_CACHE_NAMESPACE

DESTINATION_NOT_FOUND = "Destinasi tidak ditemukan"


# ---------------- Akses ----------------


def manager_scope(user: UserOut) -> uuid.UUID | None:
    """None = Admin (semua wisata); selain itu id Pengelola."""
    return None if user.role == UserRole.ADMIN else user.id


def ensure_can_manage(db: Session, user: UserOut, destination_id: uuid.UUID) -> None:
    if user.role == UserRole.ADMIN:
        allowed = crud_operations.destination_exists(db, destination_id)
    else:
        allowed = crud_operations.is_manager(db, user.id, destination_id)
    if not allowed:
        raise NotFound(DESTINATION_NOT_FOUND)


def _invalidate_public_caches() -> None:
    # SDD 4.4: data wisata / keramaian berubah -> cache pencarian & rekomendasi dibuang.
    invalidate_namespace(SEARCH_CACHE_NAMESPACE)
    invalidate_namespace(RECO_CACHE_NAMESPACE)


def _crowd_now(
    capacity: int | None, total_in: int, total_out: int, last_at: datetime | None, thresholds: Thresholds
) -> CrowdNow:
    current = current_visitors(total_in, total_out)
    ratio = crowd_ratio(current, capacity)
    return CrowdNow(
        current_visitors=current,
        today_in=total_in,
        today_out=total_out,
        capacity=capacity,
        ratio=None if ratio is None else round(ratio, 4),
        level=crowd_level(current, capacity, thresholds),
        updated_at=as_utc(last_at) if last_at else None,
    )


def _today_start() -> datetime:
    return day_start_utc(local_today())


def _run(db: Session, action):
    try:
        result = action()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


# ---------------- Input pengunjung (SDD 7.3) ----------------


def record_visit(
    db: Session, user: UserOut, destination_id: uuid.UUID, payload: VisitorLogIn
) -> VisitorLogResult:
    """Simpan log, hitung ulang jumlah di dalam & level, update crowd_status. Satu transaksi."""
    ensure_can_manage(db, user, destination_id)
    now = utc_now()
    since = _today_start()
    thresholds = get_crowd_thresholds(db)

    def action():
        try:
            capacity = crud_operations.lock_destination(db, destination_id)
        except LookupError:
            raise NotFound(DESTINATION_NOT_FOUND)
        total_in, total_out = crud_operations.totals_since(db, destination_id, since)
        try:
            after = apply_visit(current_visitors(total_in, total_out), payload.type, payload.count)
        except TooManyOut as exc:
            raise Conflict(
                f"Pengunjung keluar ({payload.count}) melebihi pengunjung yang masih di dalam ({exc.args[0]})"
            )
        crud_operations.add_log(db, destination_id, user.id, payload.type, payload.count, now)
        if payload.type == "IN":
            total_in += payload.count
        else:
            total_out += payload.count
        level = crowd_level(after, capacity, thresholds)
        crud_operations.save_crowd(db, destination_id, after, level, now)
        return _crowd_now(capacity, total_in, total_out, now, thresholds)

    crowd = _run(db, action)
    _invalidate_public_caches()
    return VisitorLogResult(
        destination_id=destination_id,
        type=payload.type,
        count=payload.count,
        recorded_at=now,
        crowd=crowd,
    )


def list_visitor_logs(
    db: Session, user: UserOut, destination_id: uuid.UUID, day: date | None, *, page: int, per_page: int
) -> dict:
    ensure_can_manage(db, user, destination_id)
    day = day or local_today()
    start, end = day_start_utc(day), day_start_utc(day + timedelta(days=1))
    total = crud_operations.count_logs(db, destination_id, start, end)
    rows = []
    if total > (page - 1) * per_page:
        rows = crud_operations.list_logs(db, destination_id, start, end, page=page, per_page=per_page)
    return {
        "data": [
            VisitorLogOut(
                type=visit_type,
                count=count,
                recorded_at=as_utc(recorded_at),
                recorded_by=Recorder(id=recorder_id, name=name) if recorder_id else None,
            )
            for visit_type, count, recorded_at, recorder_id, name in rows
        ],
        "meta": {"page": page, "per_page": per_page, "total": total},
    }


def visitor_stats(
    db: Session, user: UserOut, destination_id: uuid.UUID, start: date | None, end: date | None
) -> VisitorStats:
    """Jumlah pengunjung masuk/keluar per hari (waktu lokal)."""
    ensure_can_manage(db, user, destination_id)
    end = end or local_today()
    start = start or end - timedelta(days=6)
    if end < start:
        raise ValidationFailed({"end": "Tanggal akhir tidak boleh sebelum tanggal awal"})
    if (end - start).days + 1 > settings.VISITOR_STATS_MAX_DAYS:
        raise ValidationFailed({"end": f"Rentang maksimal {settings.VISITOR_STATS_MAX_DAYS} hari"})

    days = {start + timedelta(days=i): [0, 0] for i in range((end - start).days + 1)}
    rows = crud_operations.logs_between(
        db, destination_id, day_start_utc(start), day_start_utc(end + timedelta(days=1))
    )
    tz = local_tz()
    for recorded_at, visit_type, count in rows:
        bucket = days.get(as_utc(recorded_at).astimezone(tz).date())
        if bucket is not None:
            bucket[0 if visit_type == "IN" else 1] += count
    return VisitorStats(
        destination_id=destination_id,
        start=start,
        end=end,
        total_in=sum(v[0] for v in days.values()),
        total_out=sum(v[1] for v in days.values()),
        days=[VisitorDay(date=d, total_in=v[0], total_out=v[1]) for d, v in sorted(days.items())],
    )


# ---------------- Dashboard ----------------


def dashboard_stats(db: Session, user: UserOut) -> DashboardStats:
    scope = manager_scope(user)
    rows = crud_operations.managed_totals(db, scope, _today_start())
    thresholds = get_crowd_thresholds(db)
    levels = CrowdLevelCount()
    total_in = total_out = inside = 0
    for capacity, day_in, day_out in rows:
        current = current_visitors(day_in, day_out)
        total_in, total_out, inside = total_in + day_in, total_out + day_out, inside + current
        level = crowd_level(current, capacity, thresholds)
        name = level.value if level else "unknown"
        setattr(levels, name, getattr(levels, name) + 1)
    return DashboardStats(
        scope="all" if scope is None else "managed",
        destinations=len(rows),
        today_in=total_in,
        today_out=total_out,
        current_visitors=inside,
        crowd_levels=levels,
        businesses_pending=crud_business.count_for_review(db, BusinessStatus.PENDING),
    )


def list_managed(
    db: Session,
    user: UserOut,
    *,
    page: int,
    per_page: int,
    status: DataStatus | None = None,
    q: str | None = None,
    include_deleted: bool = False,
) -> dict:
    """Wisata yang dikelola (Admin: semua). Default tanpa wisata yang sudah dihapus."""
    scope = manager_scope(user)
    conditions = []
    if not include_deleted:
        conditions.append(Destination.deleted_at.is_(None))
    if status is not None:
        conditions.append(Destination.status == status)
    if q and q.strip():
        conditions.append(func.lower(Destination.name).like(f"%{q.strip().lower()[:100]}%"))
    total = crud_operations.count_managed(db, scope, conditions)
    rows = []
    if total > (page - 1) * per_page:
        rows = crud_operations.managed_rows(
            db, scope, _today_start(), page=page, per_page=per_page, conditions=conditions
        )
    thresholds = get_crowd_thresholds(db)
    return {
        "data": [
            ManagedDestinationItem(
                id=d.id,
                name=d.name,
                slug=d.slug,
                status=d.status,
                deleted_at=d.deleted_at,
                category=d.category,
                district=d.district,
                crowd=_crowd_now(d.capacity, day_in, day_out, last_at, thresholds),
            )
            for d, day_in, day_out, last_at in rows
        ],
        "meta": {"page": page, "per_page": per_page, "total": total},
    }


def get_managed_detail(db: Session, user: UserOut, destination_id: uuid.UUID) -> ManagedDestinationDetail:
    ensure_can_manage(db, user, destination_id)
    destination = crud_operations.get_destination_full(db, destination_id)
    if destination is None:
        raise NotFound(DESTINATION_NOT_FOUND)
    since = _today_start()
    day_in, day_out = crud_operations.totals_since(db, destination_id, since)
    last_at = crud_operations.last_log_at(db, destination_id, since)
    return ManagedDestinationDetail(
        **DestinationDetail.model_validate(destination).model_dump(),
        status=destination.status,
        deleted_at=destination.deleted_at,
        crowd_today=_crowd_now(destination.capacity, day_in, day_out, last_at, get_crowd_thresholds(db)),
    )


# ---------------- Update info wisata ----------------


DESTINATION_FIELDS = (
    "name", "category_id", "district_id", "status", "description", "address", "contact", "open_hours",
    "price_min", "price_max", "facilities", "attributes", "capacity", "lat", "lng",
)  # fmt: skip


def update_destination(
    db: Session, user: UserOut, destination_id: uuid.UUID, payload: DestinationUpdate
) -> ManagedDestinationDetail:
    """Pengelola: info operasional wisata miliknya. Admin: semua field (SDD D-02)."""
    ensure_can_manage(db, user, destination_id)
    changes = payload.model_dump(exclude_unset=True)
    if user.role != UserRole.ADMIN:
        forbidden = {f: "Hanya Admin yang boleh mengubah field ini" for f in changes if f in ADMIN_ONLY_FIELDS}
        if forbidden:
            raise ValidationFailed(forbidden)

    def action():
        try:
            crud_operations.lock_destination(db, destination_id)
        except LookupError:
            raise NotFound(DESTINATION_NOT_FOUND)
        destination = db.get(Destination, destination_id, populate_existing=True)
        before = audit.snapshot(destination, DESTINATION_FIELDS)

        price_min = changes.get("price_min", destination.price_min)
        price_max = changes.get("price_max", destination.price_max)
        if price_min is not None and price_max is not None and price_max < price_min:
            raise ValidationFailed({"price_max": "Harga maksimum tidak boleh lebih kecil dari harga minimum"})
        check_master_data(db, changes.get("category_id"), changes.get("district_id"))
        if destination.deleted_at is not None and changes.get("status", DataStatus.DRAFT) != DataStatus.DRAFT:
            raise Conflict("Wisata sudah dihapus. Pulihkan dulu sebelum mengubah status")

        for field, value in changes.items():
            if field in ("lat", "lng") and value is not None:
                value = Decimal(str(round(value, 6)))
            setattr(destination, field, value)
        destination.updated_by = user.id
        db.flush()
        audit.record(
            db,
            entity_type="destination",
            entity_id=destination_id,
            action="UPDATE",
            actor_id=user.id,
            before=before,
            after=audit.snapshot(destination, DESTINATION_FIELDS),
        )

        if "capacity" in changes:
            # Level keramaian hari ini dihitung ulang dengan kapasitas baru.
            since = _today_start()
            last_at = crud_operations.last_log_at(db, destination_id, since)
            if last_at is not None:
                current = current_visitors(*crud_operations.totals_since(db, destination_id, since))
                level = crowd_level(current, destination.capacity, get_crowd_thresholds(db))
                crud_operations.save_crowd(db, destination_id, current, level, as_utc(last_at))

    try:
        _run(db, action)
    except IntegrityError:
        raise Conflict("Sudah ada wisata lain dengan nama dan alamat yang sama")
    _invalidate_public_caches()
    return get_managed_detail(db, user, destination_id)


def check_master_data(db: Session, category_id: int | None, district_id: int | None) -> None:
    errors = {}
    if category_id is not None and db.get(Category, category_id) is None:
        errors["category_id"] = "Kategori tidak ditemukan"
    if district_id is not None and db.get(District, district_id) is None:
        errors["district_id"] = "Kecamatan tidak ditemukan"
    if errors:
        raise ValidationFailed(errors)
