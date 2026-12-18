"""Dashboard Usaha untuk Pelaku Usaha (SDD 2, 8.2: GET/PATCH /businesses/me, /products).

Hanya usaha APPROVED milik user (dependency `business_owner`). Keputusan (6 Des 2026,
bagian terbuka D-07): perubahan profil langsung berlaku tanpa verifikasi ulang, tetapi
semuanya dicatat di audit_logs sehingga Pengelola / Admin bisa menelusurinya.
"""

import uuid
from datetime import timedelta

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import BusinessOwner
from app.core.clock import local_today
from app.core.config import settings
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.storage import get_storage
from app.crud import crud_business
from app.models.business import Business, BusinessPhoto, BusinessProduct
from app.models.destination import Category, Destination
from app.models.system import VisitLog
from app.schemas.business import (
    BusinessDashboard,
    BusinessOut,
    BusinessPhotoOut,
    BusinessProfileUpdate,
    LinkedDestination,
    ProductIn,
    ProductOut,
    ProductUpdate,
)
from app.services import audit, photo_service, stats_service

PROFILE_FIELDS = ("name", "category_id", "description", "address", "contact")
PRODUCT_FIELDS = ("name", "description", "price", "sort_order", "photo_url")
PRODUCT_NOT_FOUND = "Produk tidak ditemukan"


def _business(db: Session, owner: BusinessOwner) -> Business:
    business = crud_business.get_for_review(db, owner.business_id)
    if business is None:  # dihapus di antara cek akses dan query
        raise NotFound("Usaha tidak ditemukan")
    return business


# ---------------- Dashboard & profil ----------------


def dashboard(db: Session, owner: BusinessOwner) -> BusinessDashboard:
    business = _business(db, owner)
    products = db.scalar(select(func.count()).select_from(BusinessProduct).where(BusinessProduct.business_id == business.id))
    photos = db.scalar(select(func.count()).select_from(BusinessPhoto).where(BusinessPhoto.business_id == business.id))
    linked = None
    if business.destination_id is not None:
        stats_service.flush(db)
        destination = db.get(Destination, business.destination_id)
        since = local_today() - timedelta(days=29)
        views = db.scalar(
            select(func.count()).select_from(VisitLog).where(
                VisitLog.destination_id == destination.id, VisitLog.day >= since
            )
        )
        linked = LinkedDestination(
            id=destination.id,
            name=destination.name,
            slug=destination.slug,
            status=destination.status.value,
            avg_rating=float(destination.avg_rating) if destination.avg_rating is not None else None,
            rating_count=destination.rating_count,
            quality_score=float(destination.quality_score),
            views_30d=views or 0,
        )
    return BusinessDashboard(
        business=BusinessOut.model_validate(business),
        product_count=products or 0,
        photo_count=photos or 0,
        destination=linked,
    )


def update_profile(db: Session, owner: BusinessOwner, payload: BusinessProfileUpdate) -> BusinessOut:
    business = _business(db, owner)
    changes = payload.model_dump(exclude_unset=True)
    if "category_id" in changes and db.get(Category, changes["category_id"]) is None:
        raise ValidationFailed({"category_id": "Kategori tidak ditemukan"})
    before = audit.snapshot(business, PROFILE_FIELDS)
    for field, value in changes.items():
        setattr(business, field, value)
    db.flush()
    audit.record(db, entity_type="business", entity_id=business.id, action="UPDATE", actor_id=owner.user.id,
                 before=before, after=audit.snapshot(business, PROFILE_FIELDS))  # fmt: skip
    db.commit()
    return BusinessOut.model_validate(_business(db, owner))


# ---------------- Produk / jasa ----------------


def list_products(db: Session, owner: BusinessOwner) -> list[ProductOut]:
    rows = db.scalars(
        select(BusinessProduct)
        .where(BusinessProduct.business_id == owner.business_id)
        .order_by(BusinessProduct.sort_order, BusinessProduct.created_at, BusinessProduct.id)
    )
    return [ProductOut.model_validate(p) for p in rows]


def _product(db: Session, owner: BusinessOwner, product_id: uuid.UUID) -> BusinessProduct:
    product = db.get(BusinessProduct, product_id)
    if product is None or product.business_id != owner.business_id:
        raise NotFound(PRODUCT_NOT_FOUND)
    return product


def create_product(db: Session, owner: BusinessOwner, payload: ProductIn) -> ProductOut:
    count = db.scalar(
        select(func.count()).select_from(BusinessProduct).where(BusinessProduct.business_id == owner.business_id)
    )
    if count >= settings.BUSINESS_MAX_PRODUCTS:
        raise Conflict(f"Maksimal {settings.BUSINESS_MAX_PRODUCTS} produk per usaha")
    product = BusinessProduct(business_id=owner.business_id, **payload.model_dump())
    db.add(product)
    db.flush()
    audit.record(db, entity_type="business_product", entity_id=product.id, action="CREATE",
                 actor_id=owner.user.id, after=audit.snapshot(product, PRODUCT_FIELDS))  # fmt: skip
    db.commit()
    db.refresh(product)
    return ProductOut.model_validate(product)


def update_product(db: Session, owner: BusinessOwner, product_id: uuid.UUID, payload: ProductUpdate) -> ProductOut:
    product = _product(db, owner, product_id)
    before = audit.snapshot(product, PRODUCT_FIELDS)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(product, field, value)
    db.flush()
    audit.record(db, entity_type="business_product", entity_id=product_id, action="UPDATE",
                 actor_id=owner.user.id, before=before, after=audit.snapshot(product, PRODUCT_FIELDS))  # fmt: skip
    db.commit()
    db.refresh(product)
    return ProductOut.model_validate(product)


def delete_product(db: Session, owner: BusinessOwner, product_id: uuid.UUID) -> None:
    product = _product(db, owner, product_id)
    photo_url = product.photo_url
    audit.record(db, entity_type="business_product", entity_id=product_id, action="DELETE",
                 actor_id=owner.user.id, before=audit.snapshot(product, PRODUCT_FIELDS))  # fmt: skip
    db.delete(product)
    db.commit()
    get_storage().delete(photo_url)


def set_product_photo(db: Session, owner: BusinessOwner, product_id: uuid.UUID, upload: UploadFile) -> ProductOut:
    product = _product(db, owner, product_id)
    old_url = product.photo_url
    new_url = photo_service.save_upload(upload, f"businesses/{owner.business_id}/products")
    try:
        product.photo_url = new_url
        audit.record(db, entity_type="business_product", entity_id=product_id, action="UPDATE",
                     actor_id=owner.user.id, before={"photo_url": old_url}, after={"photo_url": new_url})  # fmt: skip
        db.commit()
    except Exception:
        db.rollback()
        get_storage().delete(new_url)
        raise
    get_storage().delete(old_url)
    db.refresh(product)
    return ProductOut.model_validate(product)


# ---------------- Foto usaha ----------------


def list_photos(db: Session, owner: BusinessOwner) -> list[BusinessPhotoOut]:
    rows = db.scalars(
        select(BusinessPhoto)
        .where(BusinessPhoto.business_id == owner.business_id)
        .order_by(BusinessPhoto.sort_order, BusinessPhoto.id)
    )
    return [BusinessPhotoOut.model_validate(p) for p in rows]


def add_photo(
    db: Session, owner: BusinessOwner, upload: UploadFile, caption: str | None, sort_order: int
) -> BusinessPhotoOut:
    row = photo_service.add_business_photo(db, owner.user, owner.business_id, upload, caption, sort_order)
    return BusinessPhotoOut.model_validate(row)


def delete_photo(db: Session, owner: BusinessOwner, photo_id: int) -> None:
    photo_service.delete_business_photo(db, owner.user, owner.business_id, photo_id)
