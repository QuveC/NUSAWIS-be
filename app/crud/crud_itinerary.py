"""Query itinerary. Tidak commit sendiri: dipanggil di dalam transaksi itinerary_service."""

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.models.destination import Category, DataStatus, Destination
from app.models.itinerary import Itinerary, ItineraryItem


def get_owned(
    db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID, *, lock: bool = False
) -> Itinerary | None:
    """Itinerary milik user. Milik orang lain -> None (dijawab 404, SDD 9.2)."""
    stmt = select(Itinerary).where(Itinerary.id == itinerary_id, Itinerary.user_id == user_id)
    if lock:
        # Hanya baris itinerary (tanpa relasi), supaya FOR UPDATE tidak bentrok dengan JOIN.
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_owned_with_items(db: Session, user_id: uuid.UUID, itinerary_id: uuid.UUID) -> Itinerary | None:
    stmt = (
        select(Itinerary)
        .options(selectinload(Itinerary.items))  # destinasi ikut lewat lazy="joined"
        .where(Itinerary.id == itinerary_id, Itinerary.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    return db.scalar(stmt)


def count_by_user(db: Session, user_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(Itinerary).where(Itinerary.user_id == user_id)) or 0


def list_by_user(
    db: Session, user_id: uuid.UUID, *, page: int, per_page: int
) -> list[tuple[Itinerary, int]]:
    """Itinerary user (terbaru dulu) + jumlah item masing-masing."""
    item_count = (
        select(func.count(ItineraryItem.id))
        .where(ItineraryItem.itinerary_id == Itinerary.id)
        .correlate(Itinerary)
        .scalar_subquery()
    )
    stmt = (
        select(Itinerary, item_count)
        .where(Itinerary.user_id == user_id)
        .order_by(Itinerary.created_at.desc(), Itinerary.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    return [(row[0], row[1]) for row in db.execute(stmt)]


def max_day_no(db: Session, itinerary_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.max(ItineraryItem.day_no)).where(ItineraryItem.itinerary_id == itinerary_id)
    ) or 0


def cost_sum(db: Session, itinerary_id: uuid.UUID) -> int:
    """Jumlah est_cost (per orang) semua item."""
    return int(
        db.scalar(
            select(func.coalesce(func.sum(ItineraryItem.est_cost), 0)).where(
                ItineraryItem.itinerary_id == itinerary_id
            )
        )
        or 0
    )


def destination_ids_in(db: Session, itinerary_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(ItineraryItem.destination_id).where(ItineraryItem.itinerary_id == itinerary_id)
        )
    )


def destinations_for_items(
    db: Session, destination_ids: set[uuid.UUID], *, also_allowed: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[int | None, int | None]]:
    """{id: (price_min, price_max)} untuk destinasi yang boleh dipakai di jadwal.

    Boleh = PUBLISHED, atau sudah ada di jadwal ini sebelumnya (supaya jadwal tetap bisa
    disimpan ulang walaupun wisatanya sudah ditarik).
    """
    if not destination_ids:
        return {}
    allowed = Destination.status == DataStatus.PUBLISHED
    if also_allowed:
        allowed = allowed | Destination.id.in_(also_allowed)
    rows = db.execute(
        select(Destination.id, Destination.price_min, Destination.price_max).where(
            Destination.id.in_(destination_ids), allowed
        )
    )
    return {row.id: (row.price_min, row.price_max) for row in rows}


def delete_itinerary(db: Session, itinerary: Itinerary) -> None:
    # Item dihapus eksplisit (tidak hanya mengandalkan ON DELETE CASCADE di database).
    db.execute(delete(ItineraryItem).where(ItineraryItem.itinerary_id == itinerary.id))
    db.delete(itinerary)
    db.flush()


def replace_items(db: Session, itinerary_id: uuid.UUID, items: list[ItineraryItem]) -> None:
    db.execute(delete(ItineraryItem).where(ItineraryItem.itinerary_id == itinerary_id))
    db.add_all(items)
    db.flush()


def load_destination_extras(db: Session) -> dict[str, tuple]:
    """{id: (nama, slug kategori, kecamatan, price_min, price_max, open_hours)} wisata PUBLISHED."""
    rows = db.execute(
        select(
            Destination.id,
            Destination.name,
            Category.slug,
            Destination.district_id,
            Destination.price_min,
            Destination.price_max,
            Destination.open_hours,
        )
        .join(Category, Category.id == Destination.category_id)
        .where(Destination.status == DataStatus.PUBLISHED)
    )
    return {str(r[0]): tuple(r[1:]) for r in rows}
