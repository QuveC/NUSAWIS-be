"""Query fitur Pengelola: penugasan wisata, log pengunjung, keramaian, dashboard.

Tidak commit sendiri: dipanggil di dalam transaksi service.
"""

import uuid
from datetime import datetime

from sqlalchemy import case, delete, exists, func, insert, select, true
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, selectinload

from app.models.destination import CrowdLevel, CrowdStatus, Destination
from app.models.operations import DestinationManager, VisitorLog, VisitType
from app.models.user import User

# ---------------- Penugasan ----------------


def is_manager(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> bool:
    stmt = select(
        exists().where(
            DestinationManager.user_id == user_id, DestinationManager.destination_id == destination_id
        )
    )
    return bool(db.scalar(stmt))


def destination_exists(db: Session, destination_id: uuid.UUID) -> bool:
    return db.scalar(select(Destination.id).where(Destination.id == destination_id)) is not None


def managed_filter(user_id: uuid.UUID | None):
    """Kondisi WHERE: wisata yang dipegang user. None (Admin) = semua wisata."""
    if user_id is None:
        return true()
    return Destination.id.in_(
        select(DestinationManager.destination_id).where(DestinationManager.user_id == user_id)
    )


# ---------------- Log pengunjung ----------------


def lock_destination(db: Session, destination_id: uuid.UUID) -> int | None:
    """Kunci baris destinasi (FOR UPDATE) supaya input pengunjung bersamaan dihitung bergantian.

    Return kapasitas. Destinasi tidak ada -> LookupError.
    """
    row = db.execute(
        select(Destination.id, Destination.capacity).where(Destination.id == destination_id).with_for_update()
    ).first()
    if row is None:
        raise LookupError(destination_id)
    return row.capacity


def totals_since(db: Session, destination_id: uuid.UUID, since: datetime) -> tuple[int, int]:
    """(total masuk, total keluar) sejak `since`."""
    total_in, total_out = db.execute(
        select(
            func.coalesce(func.sum(case((VisitorLog.type == VisitType.IN, VisitorLog.count), else_=0)), 0),
            func.coalesce(func.sum(case((VisitorLog.type == VisitType.OUT, VisitorLog.count), else_=0)), 0),
        ).where(VisitorLog.destination_id == destination_id, VisitorLog.recorded_at >= since)
    ).one()
    return int(total_in), int(total_out)


def add_log(
    db: Session,
    destination_id: uuid.UUID,
    recorded_by: uuid.UUID,
    visit_type: VisitType,
    count: int,
    recorded_at: datetime,
) -> None:
    # Core insert (tanpa RETURNING id), jadi tidak bergantung pada tipe kolom id di database.
    db.execute(
        insert(VisitorLog).values(
            destination_id=destination_id,
            recorded_by=recorded_by,
            type=visit_type,
            count=count,
            recorded_at=recorded_at,
        )
    )


def save_crowd(
    db: Session, destination_id: uuid.UUID, current: int, level: CrowdLevel | None, now: datetime
) -> None:
    """Simpan keramaian terkini. Level None (kapasitas kosong) -> baris crowd_status dihapus,
    supaya wisata itu tampil "belum ada data" (SDD 7.3: keramaian tidak dihitung)."""
    if level is None:
        db.execute(delete(CrowdStatus).where(CrowdStatus.destination_id == destination_id))
        return
    upsert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = upsert(CrowdStatus).values(
        destination_id=destination_id, current_visitors=current, level=level, updated_at=now
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["destination_id"],
            set_={"current_visitors": current, "level": level, "updated_at": now},
        )
    )


def last_log_at(db: Session, destination_id: uuid.UUID, since: datetime) -> datetime | None:
    return db.scalar(
        select(func.max(VisitorLog.recorded_at)).where(
            VisitorLog.destination_id == destination_id, VisitorLog.recorded_at >= since
        )
    )


def count_logs(db: Session, destination_id: uuid.UUID, start: datetime, end: datetime) -> int:
    return db.scalar(
        select(func.count()).select_from(VisitorLog).where(
            VisitorLog.destination_id == destination_id,
            VisitorLog.recorded_at >= start,
            VisitorLog.recorded_at < end,
        )
    ) or 0


def list_logs(
    db: Session, destination_id: uuid.UUID, start: datetime, end: datetime, *, page: int, per_page: int
) -> list[tuple[VisitorLog, uuid.UUID | None, str | None]]:
    """Log dalam rentang [start, end), terbaru dulu, beserta nama pencatat."""
    stmt = (
        select(VisitorLog.type, VisitorLog.count, VisitorLog.recorded_at, User.id, User.name)
        .outerjoin(User, User.id == VisitorLog.recorded_by)
        .where(
            VisitorLog.destination_id == destination_id,
            VisitorLog.recorded_at >= start,
            VisitorLog.recorded_at < end,
        )
        .order_by(VisitorLog.recorded_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    return list(db.execute(stmt))


def logs_between(db: Session, destination_id: uuid.UUID, start: datetime, end: datetime):
    """(waktu, tipe, jumlah) dalam rentang [start, end). Dikelompokkan per hari di service
    supaya batas hari lokal sama di Postgres & SQLite."""
    return db.execute(
        select(VisitorLog.recorded_at, VisitorLog.type, VisitorLog.count).where(
            VisitorLog.destination_id == destination_id,
            VisitorLog.recorded_at >= start,
            VisitorLog.recorded_at < end,
        )
    ).all()


# ---------------- Dashboard ----------------


def _today_totals(since: datetime):
    return (
        select(
            VisitorLog.destination_id.label("destination_id"),
            func.sum(case((VisitorLog.type == VisitType.IN, VisitorLog.count), else_=0)).label("total_in"),
            func.sum(case((VisitorLog.type == VisitType.OUT, VisitorLog.count), else_=0)).label("total_out"),
            func.max(VisitorLog.recorded_at).label("last_at"),
        )
        .where(VisitorLog.recorded_at >= since)
        .group_by(VisitorLog.destination_id)
        .subquery()
    )


def count_managed(db: Session, manager_id: uuid.UUID | None, conditions=()) -> int:
    stmt = select(func.count()).select_from(Destination).where(managed_filter(manager_id), *conditions)
    return db.scalar(stmt) or 0


def managed_rows(
    db: Session,
    manager_id: uuid.UUID | None,
    since: datetime,
    *,
    page: int | None = None,
    per_page: int = 0,
    conditions=(),
):
    """Wisata yang dipegang (atau semua, untuk Admin) + total masuk/keluar sejak `since`.

    Return [(Destination, total_in, total_out, last_at)], urut nama. page None = semua.
    """
    totals = _today_totals(since)
    stmt = (
        select(Destination, totals.c.total_in, totals.c.total_out, totals.c.last_at)
        .outerjoin(totals, totals.c.destination_id == Destination.id)
        .where(managed_filter(manager_id), *conditions)
        .order_by(Destination.name, Destination.id)
    )
    if page is not None:
        stmt = stmt.offset((page - 1) * per_page).limit(per_page)
    return [(d, int(i or 0), int(o or 0), last) for d, i, o, last in db.execute(stmt).unique()]


def managed_totals(db: Session, manager_id: uuid.UUID | None, since: datetime):
    """[(capacity, total_in, total_out)] semua wisata yang dipegang, untuk ringkasan dashboard."""
    totals = _today_totals(since)
    stmt = (
        select(Destination.capacity, totals.c.total_in, totals.c.total_out)
        .outerjoin(totals, totals.c.destination_id == Destination.id)
        .where(managed_filter(manager_id), Destination.deleted_at.is_(None))
    )
    return [(cap, int(i or 0), int(o or 0)) for cap, i, o in db.execute(stmt)]


def get_destination_full(db: Session, destination_id: uuid.UUID) -> Destination | None:
    """Detail wisata apa pun statusnya (untuk Pengelola / Admin)."""
    stmt = (
        select(Destination)
        .options(selectinload(Destination.photos))
        .where(Destination.id == destination_id)
        .execution_options(populate_existing=True)
    )
    return db.scalars(stmt).unique().first()
