"""Daftar, pencarian, dan detail destinasi (SDD 7.1 - 7.3).

Alur pencarian (SDD 7.1):
1. Normalisasi kata kunci: trim, huruf kecil, maksimal 100 karakter.
2. Cari dengan websearch_to_tsquery pada search_vector, urut ts_rank.
3. Kalau tidak ada hasil, cari ulang dengan pg_trgm: similarity(name, q) > 0.3.
4. Hasil disimpan di Redis (kunci = hash kata kunci + filter + halaman), TTL 5 menit.
"""

import hashlib
import json
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.core.cache import cache_get_or_load, namespaced_key
from app.core.config import settings
from app.core.errors import NotFound, ValidationFailed
from app.crud import crud_destination
from app.crud.crud_destination import DestinationFilters, GroupOption, SearchMode, SortOption
from app.models.destination import CrowdLevel
from app.schemas.destination import DestinationDetail, DestinationListItem
from app.services import stats_service

# Naikkan versinya (invalidate_namespace) kalau data destinasi berubah supaya cache lama dibuang.
SEARCH_CACHE_NAMESPACE = "search"


# ---------------- Normalisasi input ----------------


def normalize_query(q: str | None) -> str | None:
    """'  Pantai   BATU ' -> 'pantai batu'. Kosong -> None."""
    if q is None:
        return None
    q = " ".join(q.split()).lower()[: settings.SEARCH_MAX_LENGTH].strip()
    return q or None


def normalize_facilities(values: Sequence[str] | None) -> tuple[str, ...]:
    """Terima `?facilities=Parkir&facilities=Toilet` maupun `?facilities=Parkir,Toilet`."""
    cleaned = {" ".join(part.split()) for value in values or [] for part in value.split(",")}
    cleaned.discard("")
    return tuple(sorted(cleaned))  # diurutkan supaya urutan input tidak mengubah kunci cache


def normalize_crowd_levels(values: Sequence[str] | None) -> tuple[str, ...]:
    """Terima `?crowd_level=SEPI&crowd_level=SEDANG` maupun `?crowd_level=sepi,sedang`."""
    levels = {part.strip().upper() for value in values or [] for part in value.split(",")}
    levels.discard("")
    allowed = {level.value for level in CrowdLevel}
    if levels - allowed:
        raise ValidationFailed({"crowd_level": f"Pilihan: {', '.join(sorted(allowed))}"})
    return tuple(sorted(levels))


# ---------------- Daftar & pencarian ----------------


def _cache_key(filters: DestinationFilters, sort: str, group_by: str | None, page: int, per_page: int) -> str:
    raw = json.dumps(
        [filters.__dict__, sort, group_by, page, per_page], sort_keys=True, separators=(",", ":")
    )
    return namespaced_key(SEARCH_CACHE_NAMESPACE, hashlib.sha256(raw.encode()).hexdigest()[:32])


def _load_page(
    db: Session,
    filters: DestinationFilters,
    sort: SortOption,
    group_by: GroupOption | None,
    page: int,
    per_page: int,
) -> dict:
    mode: SearchMode = "fulltext"
    total = crud_destination.count_destinations(db, filters, mode)
    if total == 0 and filters.q and crud_destination.is_postgres(db):
        mode = "trigram"  # SDD 7.1 langkah 3: fallback pg_trgm
        total = crud_destination.count_destinations(db, filters, mode)

    items = []
    if total > (page - 1) * per_page:  # halaman di luar jangkauan -> data kosong, tanpa query
        items = crud_destination.list_destinations(
            db, filters, sort=sort, group_by=group_by, page=page, per_page=per_page, mode=mode
        )
    return {
        "data": [DestinationListItem.model_validate(d).model_dump(mode="json") for d in items],
        "meta": {"page": page, "per_page": per_page, "total": total},
    }


def list_destinations(
    db: Session,
    *,
    q: str | None = None,
    category_id: int | None = None,
    district_id: int | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    facilities: Sequence[str] | None = None,
    crowd_levels: Sequence[str] | None = None,
    sort: SortOption | None = None,
    group_by: GroupOption | None = None,
    page: int = 1,
    per_page: int = settings.PAGE_SIZE,
) -> dict:
    """Satu halaman daftar destinasi PUBLISHED: `{ data, meta }`."""
    filters = DestinationFilters(
        q=normalize_query(q),
        category_id=category_id,
        district_id=district_id,
        max_price=max_price,
        min_rating=min_rating,
        facilities=normalize_facilities(facilities),
        crowd_levels=normalize_crowd_levels(crowd_levels),
    )
    # Tanpa pilihan: urut relevansi kalau ada kata kunci, selain itu urut nama.
    sort = sort or ("relevance" if filters.q else "name")

    result = cache_get_or_load(
        _cache_key(filters, sort, group_by, page, per_page),
        lambda: _load_page(db, filters, sort, group_by, page, per_page),
        ttl=settings.SEARCH_CACHE_TTL_SECONDS,
    )
    # Log anonim (SDD 5.5), dicatat juga saat hasil diambil dari cache.
    filter_log = {k: v for k, v in filters.__dict__.items() if k != "q"} | {"sort": sort, "group_by": group_by}
    queued = stats_service.record_search(filters.q, filter_log, result["meta"]["total"], page)
    stats_service.maybe_flush(db, queued)
    return result


# ---------------- Detail ----------------


def get_detail(db: Session, slug: str) -> DestinationDetail:
    destination = crud_destination.get_published_by_slug(db, slug)
    if destination is None:
        raise NotFound("Destinasi tidak ditemukan")
    detail = DestinationDetail.model_validate(destination)
    stats_service.maybe_flush(db, stats_service.record_visit(destination.id))  # log anonim
    return detail
