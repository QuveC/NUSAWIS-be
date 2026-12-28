"""Fitur Pengelola (SDD 8.2): input pengunjung, statistik, update info wisata, dashboard.

Pengelola hanya bisa mengakses wisata yang ditugaskan kepadanya; Admin semua wisata.
Wisata yang bukan miliknya -> 404.
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, pengelola_or_admin
from app.core.config import settings
from app.models.destination import DataStatus
from app.schemas.admin import PhotoAdminOut, PhotoUpdate
from app.schemas.common import Page
from app.schemas.kpi import DashboardKpi
from app.schemas.pengelola import (
    DashboardStats,
    DestinationUpdate,
    ManagedDestinationDetail,
    ManagedDestinationItem,
    VisitorLogIn,
    VisitorLogOut,
    VisitorLogResult,
    VisitorStats,
)
from app.schemas.user import UserOut
from app.services import kpi_service, pengelola_service, photo_service

destinations_router = APIRouter(prefix="/destinations", tags=["Pengelola"])
dashboard_router = APIRouter(prefix="/dashboard", tags=["Pengelola"])

_page = Query(1, ge=1)
_per_page = Query(settings.PAGE_SIZE, ge=1, le=settings.MAX_PAGE_SIZE)


# ---------------- Wisata ----------------


@destinations_router.post(
    "/{destination_id}/visitor-logs",
    response_model=VisitorLogResult,
    status_code=status.HTTP_201_CREATED,
    summary="Input pengunjung masuk / keluar",
)
def record_visit(
    destination_id: uuid.UUID,
    payload: VisitorLogIn,
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Jumlah pengunjung di dalam dan tingkat keramaian langsung dihitung ulang (SDD 7.3):
    `rasio = di dalam / kapasitas`, SEPI < 0.40 <= SEDANG <= 0.75 < RAMAI. Hitungan direset
    setiap pukul 00:00 WIB. Keluar lebih banyak dari yang di dalam -> 409."""
    return pengelola_service.record_visit(db, user, destination_id, payload)


@destinations_router.get(
    "/{destination_id}/visitor-logs", response_model=Page[VisitorLogOut], summary="Riwayat input pengunjung"
)
def list_visitor_logs(
    destination_id: uuid.UUID,
    day: date | None = Query(None, alias="date", description="Tanggal (WIB). Default hari ini"),
    page: int = _page,
    per_page: int = _per_page,
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Terbaru dulu, beserta nama pencatat."""
    return pengelola_service.list_visitor_logs(db, user, destination_id, day, page=page, per_page=per_page)


@destinations_router.get(
    "/{destination_id}/visitor-stats", response_model=VisitorStats, summary="Jumlah pengunjung per hari"
)
def visitor_stats(
    destination_id: uuid.UUID,
    start: date | None = Query(None, description="Default 6 hari sebelum `end`"),
    end: date | None = Query(None, description="Default hari ini (WIB)"),
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Total masuk & keluar per hari, maksimal 31 hari."""
    return pengelola_service.visitor_stats(db, user, destination_id, start, end)


@destinations_router.patch(
    "/{destination_id}", response_model=ManagedDestinationDetail, summary="Update informasi wisata"
)
def update_destination(
    destination_id: uuid.UUID,
    payload: DestinationUpdate,
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Ubah info operasional: deskripsi, alamat, kontak, jam buka, harga, fasilitas, kapasitas,
    koordinat. Hanya field yang dikirim yang diubah. Nama, kategori, kecamatan, dan status
    wisata wewenang Admin."""
    return pengelola_service.update_destination(db, user, destination_id, payload)


# ---------------- Dashboard ----------------


@dashboard_router.get("/stats", response_model=DashboardStats, summary="Ringkasan dashboard hari ini")
def dashboard_stats(user: UserOut = Depends(pengelola_or_admin), db: Session = Depends(get_db)):
    """Pengelola: wisata miliknya. Admin: semua wisata."""
    return pengelola_service.dashboard_stats(db, user)


@dashboard_router.get(
    "/destinations", response_model=Page[ManagedDestinationItem], summary="Wisata yang saya kelola"
)
def list_managed(
    status_filter: DataStatus | None = Query(None, alias="status", description="DRAFT / VERIFIED / PUBLISHED"),
    q: str | None = Query(None, max_length=100, description="Cari nama wisata"),
    include_deleted: bool = Query(False, description="Ikutkan wisata yang sudah dihapus Admin"),
    page: int = _page,
    per_page: int = _per_page,
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Urut nama, termasuk yang belum PUBLISHED, dengan jumlah pengunjung & keramaian hari ini.
    Admin: semua wisata (SDD "Lihat Daftar Destinasi Wisata")."""
    return pengelola_service.list_managed(
        db, user, page=page, per_page=per_page, status=status_filter, q=q, include_deleted=include_deleted
    )


@dashboard_router.get(
    "/destinations/{destination_id}", response_model=ManagedDestinationDetail, summary="Informasi wisata saya"
)
def get_managed(destination_id: uuid.UUID, user: UserOut = Depends(pengelola_or_admin), db: Session = Depends(get_db)):
    return pengelola_service.get_managed_detail(db, user, destination_id)


@dashboard_router.get("/kpi", response_model=DashboardKpi, summary="KPI dashboard")
def dashboard_kpi(
    days: int = Query(30, ge=1, le=settings.KPI_MAX_DAYS),
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Kunjungan halaman, wisata terpopuler, pengunjung masuk, dan rating `days` hari terakhir.
    Pengelola: wisata miliknya. Admin: seluruh sistem + statistik pencarian, akun, usaha
    (Dashboard Pemerintah)."""
    return kpi_service.dashboard_kpi(db, user, days)


# ---------------- Foto wisata ----------------


@destinations_router.get("/{destination_id}/photos", response_model=list[PhotoAdminOut], summary="Foto wisata")
def list_photos(destination_id: uuid.UUID, user: UserOut = Depends(pengelola_or_admin), db: Session = Depends(get_db)):
    return photo_service.list_destination_photos(db, user, destination_id)


@destinations_router.post(
    "/{destination_id}/photos", response_model=PhotoAdminOut, status_code=status.HTTP_201_CREATED, summary="Upload foto wisata"
)
def upload_photo(
    destination_id: uuid.UUID,
    file: UploadFile = File(..., description="JPG / PNG / WebP, maks. 2 MB"),
    caption: str | None = Form(None, max_length=150),
    sort_order: int | None = Form(None, ge=0, le=1000, description="Kosong = paling belakang, 0 = sampul"),
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Jenis file dicek dari isinya, bukan dari nama. Nama file diacak. Maks. 20 foto."""
    return photo_service.add_destination_photo(db, user, destination_id, file, caption, sort_order)


@destinations_router.patch(
    "/{destination_id}/photos/{photo_id}", response_model=PhotoAdminOut, summary="Ubah keterangan / urutan foto"
)
def update_photo(
    destination_id: uuid.UUID,
    photo_id: int,
    payload: PhotoUpdate,
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    return photo_service.update_destination_photo(db, user, destination_id, photo_id, payload)


@destinations_router.delete(
    "/{destination_id}/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Hapus foto wisata"
)
def delete_photo(
    destination_id: uuid.UUID, photo_id: int, user: UserOut = Depends(pengelola_or_admin), db: Session = Depends(get_db)
):
    photo_service.delete_destination_photo(db, user, destination_id, photo_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
