"""Itinerary & estimasi budget (SDD 7.7, 8.2). Khusus User, hanya itinerary miliknya."""

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, only_user
from app.core.config import settings
from app.schemas.common import Page
from app.schemas.itinerary import (
    ItineraryBudget,
    ItineraryCreate,
    ItineraryDetail,
    ItineraryItemsIn,
    ItinerarySummary,
    ItineraryUpdate,
)
from app.schemas.user import UserOut
from app.services import itinerary_service

router = APIRouter(prefix="/itineraries", tags=["Itinerary"])


@router.post("", response_model=ItineraryDetail, status_code=status.HTTP_201_CREATED, summary="Buat itinerary")
def create_itinerary(payload: ItineraryCreate, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Itinerary baru tanpa jadwal. Isi jadwal lewat `PATCH /itineraries/{id}/items`.
    Tanggal mulai tidak boleh sebelum hari ini (WIB)."""
    return itinerary_service.create(db, user.id, payload)


@router.get("", response_model=Page[ItinerarySummary], summary="Daftar itinerary saya")
def list_itineraries(
    page: int = Query(1, ge=1),
    per_page: int = Query(settings.PAGE_SIZE, ge=1, le=settings.MAX_PAGE_SIZE),
    user: UserOut = Depends(only_user),
    db: Session = Depends(get_db),
):
    """Terbaru dulu."""
    return itinerary_service.list_mine(db, user.id, page=page, per_page=per_page)


@router.get("/{itinerary_id}", response_model=ItineraryDetail, summary="Detail itinerary + jadwal")
def get_itinerary(itinerary_id: uuid.UUID, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Jadwal urut per hari. Tiap jadwal membawa `warnings` (di luar jam buka, sedang RAMAI,
    wisata sudah tidak tersedia). Itinerary milik orang lain -> 404."""
    return itinerary_service.get_detail(db, user.id, itinerary_id)


@router.patch("/{itinerary_id}", response_model=ItineraryDetail, summary="Ubah judul, tanggal, jumlah orang, batas budget")
def update_itinerary(
    itinerary_id: uuid.UUID,
    payload: ItineraryUpdate,
    user: UserOut = Depends(only_user),
    db: Session = Depends(get_db),
):
    """Tanggal tidak bisa dipersingkat kalau masih ada jadwal di hari yang terpotong (422).
    `budget_limit: null` = hapus batas budget."""
    return itinerary_service.update(db, user.id, itinerary_id, payload)


@router.delete("/{itinerary_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Hapus itinerary")
def delete_itinerary(itinerary_id: uuid.UUID, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    itinerary_service.delete(db, user.id, itinerary_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{itinerary_id}/items", response_model=ItineraryDetail, summary="Simpan jadwal (ganti seluruhnya)")
def replace_items(
    itinerary_id: uuid.UUID,
    payload: ItineraryItemsIn,
    user: UserOut = Depends(only_user),
    db: Session = Depends(get_db),
):
    """Kirim **seluruh** jadwal; jadwal lama diganti. `items: []` = kosongkan jadwal.

    - `day_no` harus dalam rentang tanggal perjalanan.
    - Jam di hari yang sama tidak boleh bertabrakan.
    - `est_cost` kosong = (price_min + price_max) / 2 destinasi.

    Satu item salah -> 422 dengan `details` per item (mis. `items.2.start_time`), tidak ada yang disimpan.
    """
    return itinerary_service.replace_items(db, user.id, itinerary_id, payload)


@router.get("/{itinerary_id}/budget", response_model=ItineraryBudget, summary="Estimasi budget")
def get_budget(itinerary_id: uuid.UUID, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Total = jumlah biaya semua jadwal x jumlah orang, ringkasan per hari, dan status
    OK / OVER terhadap `budget_limit`."""
    return itinerary_service.get_budget(db, user.id, itinerary_id)
