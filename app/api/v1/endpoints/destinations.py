"""GET /destinations dan GET /destinations/:slug (SDD 8.2). Boleh diakses tanpa login."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import settings
from app.crud.crud_destination import GroupOption, SortOption
from app.schemas.common import Page
from app.schemas.destination import DestinationDetail, DestinationListItem
from app.services import destination_service

router = APIRouter(prefix="/destinations", tags=["Destinasi"])

MAX_INT = 2_147_483_647  # batas kolom INTEGER


@router.get("", response_model=Page[DestinationListItem], summary="Cari, filter, urutkan, kelompokkan wisata")
def list_destinations(
    q: str | None = Query(None, description="Kata kunci (maks. 100 karakter)"),
    category_id: int | None = Query(None, ge=1, le=32767, description="Filter kategori"),
    district_id: int | None = Query(None, ge=1, le=32767, description="Filter kecamatan"),
    max_price: int | None = Query(None, ge=0, le=MAX_INT, description="Harga maksimum (Rp). 0 = gratis"),
    min_rating: float | None = Query(None, ge=0, le=5, description="Rating minimum"),
    facilities: list[str] | None = Query(
        None, description="Wajib punya semua fasilitas ini: `?facilities=Parkir&facilities=Toilet`"
    ),
    crowd_level: list[str] | None = Query(
        None, description="SEPI / SEDANG / RAMAI, boleh lebih dari satu: `?crowd_level=SEPI,SEDANG`"
    ),
    sort: SortOption | None = Query(
        None,
        description="relevance | name | price_asc | price_desc | rating | updated (terbaru diperbarui). "
        "Default: relevance kalau ada `q`, selain itu name",
    ),
    group_by: GroupOption | None = Query(None, description="Kelompokkan per category atau district"),
    page: int = Query(1, ge=1),
    per_page: int = Query(settings.PAGE_SIZE, ge=1, le=settings.MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
):
    return destination_service.list_destinations(
        db,
        q=q,
        category_id=category_id,
        district_id=district_id,
        max_price=max_price,
        min_rating=min_rating,
        facilities=facilities,
        crowd_levels=crowd_level,
        sort=sort,
        group_by=group_by,
        page=page,
        per_page=per_page,
    )


@router.get("/{slug}", response_model=DestinationDetail, summary="Detail wisata")
def get_destination(slug: str, db: Session = Depends(get_db)):
    """Termasuk galeri foto dan tingkat keramaian. Wisata yang belum PUBLISHED -> 404."""
    return destination_service.get_detail(db, slug)
