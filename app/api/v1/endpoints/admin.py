"""Fitur Admin (SDD 8.2, 9.1): data dasar, destinasi, akun & peran, penugasan, audit.

Daftar kategori, kecamatan, fasilitas, dan ambang keramaian boleh dibaca siapa saja
(dipakai form & filter frontend); mengubahnya khusus Admin.
"""

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, only_admin
from app.core.config import settings
from app.models.user import UserRole
from app.schemas.admin import (
    ActiveUpdate,
    AuditLogOut,
    CategoryCount,
    CategoryIn,
    CategoryUpdate,
    CrowdThresholdsIn,
    CrowdThresholdsOut,
    DestinationCreate,
    DistrictCount,
    ManagerOut,
    NamedItem,
    NameIn,
    RoleUpdate,
    UserAdminOut,
    UserCreate,
)
from app.schemas.common import Page
from app.schemas.pengelola import ManagedDestinationDetail
from app.schemas.user import UserOut
from app.services import admin_service, settings_service

router = APIRouter(tags=["Admin"])
_page = Query(1, ge=1)
_per_page = Query(settings.PAGE_SIZE, ge=1, le=settings.MAX_PAGE_SIZE)
NO_CONTENT = status.HTTP_204_NO_CONTENT


# ---------------- Kategori ----------------


@router.get("/categories", response_model=list[CategoryCount], summary="Daftar kategori")
def list_categories(db: Session = Depends(get_db)):
    """Publik. Termasuk jumlah wisata PUBLISHED per kategori."""
    return admin_service.list_categories(db)


@router.post("/categories", response_model=CategoryCount, status_code=201, summary="Tambah kategori")
def create_category(payload: CategoryIn, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    return admin_service.create_category(db, admin, payload)


@router.patch("/categories/{category_id}", response_model=CategoryCount, summary="Ubah kategori")
def update_category(
    category_id: int, payload: CategoryUpdate, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)
):
    return admin_service.update_category(db, admin, category_id, payload)


@router.delete("/categories/{category_id}", status_code=NO_CONTENT, summary="Hapus kategori")
def delete_category(category_id: int, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    """Kategori yang masih dipakai wisata / usaha -> 409."""
    admin_service.delete_category(db, admin, category_id)
    return Response(status_code=NO_CONTENT)


# ---------------- Kecamatan ----------------


@router.get("/districts", response_model=list[DistrictCount], summary="Daftar kecamatan")
def list_districts(db: Session = Depends(get_db)):
    return admin_service.list_districts(db)


@router.post("/districts", response_model=NamedItem, status_code=201, summary="Tambah kecamatan")
def create_district(payload: NameIn, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    return admin_service.create_district(db, admin, payload)


@router.patch("/districts/{district_id}", response_model=NamedItem, summary="Ubah kecamatan")
def update_district(district_id: int, payload: NameIn, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    return admin_service.update_district(db, admin, district_id, payload)


@router.delete("/districts/{district_id}", status_code=NO_CONTENT, summary="Hapus kecamatan")
def delete_district(district_id: int, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    admin_service.delete_district(db, admin, district_id)
    return Response(status_code=NO_CONTENT)


# ---------------- Fasilitas ----------------


@router.get("/facilities", response_model=list[NamedItem], summary="Daftar fasilitas baku")
def list_facilities(db: Session = Depends(get_db)):
    """Pilihan fasilitas untuk form & filter."""
    return admin_service.list_facilities(db)


@router.post("/facilities", response_model=NamedItem, status_code=201, summary="Tambah fasilitas")
def create_facility(payload: NameIn, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    return admin_service.create_facility(db, admin, payload)


@router.patch("/facilities/{facility_id}", response_model=NamedItem, summary="Ubah fasilitas")
def update_facility(facility_id: int, payload: NameIn, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    return admin_service.update_facility(db, admin, facility_id, payload)


@router.delete("/facilities/{facility_id}", status_code=NO_CONTENT, summary="Hapus fasilitas")
def delete_facility(facility_id: int, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    admin_service.delete_facility(db, admin, facility_id)
    return Response(status_code=NO_CONTENT)


# ---------------- Ambang keramaian ----------------


@router.get("/settings/crowd-thresholds", response_model=CrowdThresholdsOut, summary="Ambang keramaian")
def get_crowd_thresholds(db: Session = Depends(get_db)):
    t = settings_service.get_crowd_thresholds(db)
    return CrowdThresholdsOut(sedang=t.sedang, ramai=t.ramai)


@router.put("/settings/crowd-thresholds", response_model=CrowdThresholdsOut, summary="Ubah ambang keramaian")
def set_crowd_thresholds(
    payload: CrowdThresholdsIn, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)
):
    """Level keramaian yang masih segar hari ini langsung dihitung ulang."""
    t = settings_service.set_crowd_thresholds(db, admin.id, payload.sedang, payload.ramai)
    return CrowdThresholdsOut(sedang=t.sedang, ramai=t.ramai)


# ---------------- Destinasi ----------------


@router.post("/destinations", response_model=ManagedDestinationDetail, status_code=201, summary="Tambah destinasi")
def create_destination(payload: DestinationCreate, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    """Default DRAFT. Nama mirip wisata lain -> 409 dengan daftar nama mirip; kirim
    `force: true` kalau memang berbeda. Slug dibuat dari nama kalau kosong."""
    return admin_service.create_destination(db, admin, payload)


@router.delete("/destinations/{destination_id}", status_code=NO_CONTENT, summary="Hapus destinasi (soft delete)")
def delete_destination(destination_id: uuid.UUID, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    """Wisata ditarik dari publik (DRAFT) dan ditandai terhapus. Rating, favorit, dan
    riwayat tetap ada; bisa dipulihkan."""
    admin_service.delete_destination(db, admin, destination_id)
    return Response(status_code=NO_CONTENT)


@router.post(
    "/destinations/{destination_id}/restore", response_model=ManagedDestinationDetail, summary="Pulihkan destinasi"
)
def restore_destination(destination_id: uuid.UUID, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    """Status tetap DRAFT sampai diterbitkan lagi lewat PATCH."""
    return admin_service.restore_destination(db, admin, destination_id)


@router.get("/destinations/{destination_id}/managers", response_model=list[ManagerOut], summary="Pengelola wisata")
def list_managers(destination_id: uuid.UUID, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    return admin_service.list_managers(db, destination_id)


@router.put(
    "/destinations/{destination_id}/managers/{user_id}",
    response_model=list[ManagerOut],
    summary="Tugaskan Pengelola ke wisata",
)
def assign_manager(
    destination_id: uuid.UUID, user_id: uuid.UUID, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)
):
    """Akun harus ber-role PENGELOLA. Memanggil berulang kali tetap sukses."""
    return admin_service.assign_manager(db, admin, destination_id, user_id)


@router.delete(
    "/destinations/{destination_id}/managers/{user_id}",
    response_model=list[ManagerOut],
    summary="Lepas Pengelola dari wisata",
)
def unassign_manager(
    destination_id: uuid.UUID, user_id: uuid.UUID, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)
):
    return admin_service.unassign_manager(db, admin, destination_id, user_id)


# ---------------- Akun & peran ----------------


@router.get("/users", response_model=Page[UserAdminOut], summary="Daftar akun")
def list_users(
    role: UserRole | None = None,
    q: str | None = Query(None, max_length=100, description="Cari nama / email"),
    page: int = _page,
    per_page: int = _per_page,
    admin: UserOut = Depends(only_admin),
    db: Session = Depends(get_db),
):
    return admin_service.list_users(db, role, q, page=page, per_page=per_page)


@router.post("/users", response_model=UserAdminOut, status_code=201, summary="Buat akun (mis. Pengelola)")
def create_user(payload: UserCreate, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)):
    return admin_service.create_user(db, admin, payload)


@router.patch("/users/{user_id}/role", response_model=UserAdminOut, summary="Ubah peran akun")
def change_role(
    user_id: uuid.UUID, payload: RoleUpdate, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)
):
    """Sesi akun itu langsung berakhir. Peran selain PENGELOLA melepas semua penugasan
    wisatanya. Tidak bisa mengubah akun sendiri (409)."""
    return admin_service.change_role(db, admin, user_id, payload.role)


@router.patch("/users/{user_id}/active", response_model=UserAdminOut, summary="Aktifkan / nonaktifkan akun")
def set_active(
    user_id: uuid.UUID, payload: ActiveUpdate, admin: UserOut = Depends(only_admin), db: Session = Depends(get_db)
):
    return admin_service.set_active(db, admin, user_id, payload.is_active)


# ---------------- Audit ----------------


@router.get("/audit-logs", response_model=Page[AuditLogOut], summary="Riwayat perubahan data")
def list_audit_logs(
    entity_type: str | None = Query(None, max_length=40, description="destination, category, user, business, ..."),
    entity_id: str | None = Query(None, max_length=64),
    actor_id: uuid.UUID | None = None,
    page: int = _page,
    per_page: int = _per_page,
    admin: UserOut = Depends(only_admin),
    db: Session = Depends(get_db),
):
    """Terbaru dulu."""
    return admin_service.list_audit_logs(
        db, entity_type=entity_type, entity_id=entity_id, actor_id=actor_id, page=page, per_page=per_page
    )
