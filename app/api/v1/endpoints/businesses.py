"""POST /businesses, GET /businesses/me (SDD 8.2: ajukan usaha, cek status). Khusus User."""

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import BusinessOwner, business_owner, get_db, only_user, pengelola_or_admin
from app.core.config import settings
from app.models.business import BusinessStatus
from app.schemas.common import Page
from app.schemas.business import (
    BusinessCreate,
    BusinessDashboard,
    BusinessOut,
    BusinessPhotoOut,
    BusinessProfileUpdate,
    BusinessReview,
    BusinessReviewOut,
    ProductIn,
    ProductOut,
    ProductUpdate,
)
from app.schemas.user import UserOut
from app.services import business_owner_service, business_service

router = APIRouter(prefix="/businesses", tags=["Usaha"])


@router.post("", response_model=BusinessOut, status_code=status.HTTP_201_CREATED, summary="Ajukan usaha")
def submit_business(payload: BusinessCreate, user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Pengajuan berstatus PENDING sampai diverifikasi Pengelola.
    Masih punya usaha PENDING / APPROVED -> 409."""
    return business_service.submit(db, user.id, payload)


@router.get("/me", response_model=BusinessOut, summary="Cek status verifikasi usaha saya")
def get_my_business(user: UserOut = Depends(only_user), db: Session = Depends(get_db)):
    """Pengajuan terbaru: PENDING, APPROVED, atau REJECTED (beserta alasannya).
    Belum pernah mengajukan -> 404."""
    return business_service.get_my_business(db, user.id)


# ---------------- Verifikasi (Pengelola / Admin) ----------------


@router.get("", response_model=Page[BusinessReviewOut], summary="Daftar pengajuan usaha (verifikasi)")
def list_businesses(
    status_filter: BusinessStatus | None = Query(None, alias="status", description="PENDING / APPROVED / REJECTED"),
    page: int = Query(1, ge=1),
    per_page: int = Query(settings.PAGE_SIZE, ge=1, le=settings.MAX_PAGE_SIZE),
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """PENDING diurutkan dari yang paling lama menunggu; status lain terbaru dulu."""
    return business_service.list_for_review(db, status_filter, page=page, per_page=per_page)


@router.get("/{business_id}", response_model=BusinessReviewOut, summary="Detail pengajuan usaha (verifikasi)")
def get_business(business_id: uuid.UUID, user: UserOut = Depends(pengelola_or_admin), db: Session = Depends(get_db)):
    return business_service.get_for_review(db, business_id)


@router.patch("/{business_id}/review", response_model=BusinessReviewOut, summary="Terima / tolak pengajuan usaha")
def review_business(
    business_id: uuid.UUID,
    payload: BusinessReview,
    user: UserOut = Depends(pengelola_or_admin),
    db: Session = Depends(get_db),
):
    """Hanya pengajuan PENDING (sudah diputuskan -> 409). REJECTED wajib `reject_reason`.
    APPROVED boleh menautkan `destination_id` ke wisata yang sudah ada."""
    return business_service.review(db, user.id, business_id, payload)


# ---------------- Dashboard Usaha (Pelaku Usaha) ----------------


@router.get("/me/dashboard", response_model=BusinessDashboard, summary="Dashboard Usaha")
def business_dashboard(owner: BusinessOwner = Depends(business_owner), db: Session = Depends(get_db)):
    """Khusus Pelaku Usaha (usaha APPROVED). Belum disetujui -> 403."""
    return business_owner_service.dashboard(db, owner)


@router.patch("/me", response_model=BusinessOut, summary="Edit profil usaha")
def update_my_business(
    payload: BusinessProfileUpdate, owner: BusinessOwner = Depends(business_owner), db: Session = Depends(get_db)
):
    """Langsung berlaku tanpa verifikasi ulang; perubahan tercatat di riwayat audit."""
    return business_owner_service.update_profile(db, owner, payload)


@router.get("/me/products", response_model=list[ProductOut], summary="Produk / jasa usaha saya")
def list_products(owner: BusinessOwner = Depends(business_owner), db: Session = Depends(get_db)):
    return business_owner_service.list_products(db, owner)


@router.post("/me/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED, summary="Tambah produk")
def create_product(payload: ProductIn, owner: BusinessOwner = Depends(business_owner), db: Session = Depends(get_db)):
    return business_owner_service.create_product(db, owner, payload)


@router.patch("/me/products/{product_id}", response_model=ProductOut, summary="Ubah produk")
def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    owner: BusinessOwner = Depends(business_owner),
    db: Session = Depends(get_db),
):
    return business_owner_service.update_product(db, owner, product_id, payload)


@router.delete("/me/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Hapus produk")
def delete_product(product_id: uuid.UUID, owner: BusinessOwner = Depends(business_owner), db: Session = Depends(get_db)):
    business_owner_service.delete_product(db, owner, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/products/{product_id}/photo", response_model=ProductOut, summary="Upload foto produk")
def upload_product_photo(
    product_id: uuid.UUID,
    file: UploadFile = File(..., description="JPG / PNG / WebP, maks. 2 MB"),
    owner: BusinessOwner = Depends(business_owner),
    db: Session = Depends(get_db),
):
    """Menggantikan foto lama (file lama dihapus)."""
    return business_owner_service.set_product_photo(db, owner, product_id, file)


@router.get("/me/photos", response_model=list[BusinessPhotoOut], summary="Foto usaha saya")
def list_photos(owner: BusinessOwner = Depends(business_owner), db: Session = Depends(get_db)):
    return business_owner_service.list_photos(db, owner)


@router.post("/me/photos", response_model=BusinessPhotoOut, status_code=status.HTTP_201_CREATED, summary="Upload foto usaha")
def upload_photo(
    file: UploadFile = File(..., description="JPG / PNG / WebP, maks. 2 MB"),
    caption: str | None = Form(None, max_length=150),
    sort_order: int = Form(0, ge=0, le=1000),
    owner: BusinessOwner = Depends(business_owner),
    db: Session = Depends(get_db),
):
    """Maks. 10 foto."""
    return business_owner_service.add_photo(db, owner, file, caption, sort_order)


@router.delete("/me/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Hapus foto usaha")
def delete_photo(photo_id: int, owner: BusinessOwner = Depends(business_owner), db: Session = Depends(get_db)):
    business_owner_service.delete_photo(db, owner, photo_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
