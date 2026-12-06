"""Foto wisata (Admin & Pengelola miliknya) dan foto usaha (Pelaku Usaha). SDD 6.3.

File disimpan dulu, baru baris database. Kalau simpan ke database gagal, file dihapus lagi;
kalau foto dihapus, file ikut dihapus setelah commit berhasil.
"""

import uuid

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.cache import RECO_CACHE_NAMESPACE, invalidate_namespace
from app.core.config import settings
from app.core.errors import Conflict, NotFound
from app.core.storage import get_storage, read_image
from app.models.business import BusinessPhoto
from app.models.destination import DestinationPhoto
from app.schemas.admin import PhotoAdminOut, PhotoUpdate
from app.schemas.text import clean_single_line
from app.schemas.user import UserOut
from app.services import audit
from app.services.destination_service import SEARCH_CACHE_NAMESPACE
from app.services.pengelola_service import ensure_can_manage

PHOTO_NOT_FOUND = "Foto tidak ditemukan"


def _invalidate_public_caches() -> None:
    invalidate_namespace(SEARCH_CACHE_NAMESPACE)  # foto sampul tampil di daftar wisata
    invalidate_namespace(RECO_CACHE_NAMESPACE)


def _store(db: Session, upload: UploadFile, folder: str, build_row, *, entity_type: str, entity_id, actor_id):
    data, ext = read_image(upload)
    storage = get_storage()
    url = storage.save(data, ext, folder)
    try:
        row = build_row(url)
        db.add(row)
        db.flush()
        audit.record(db, entity_type=entity_type, entity_id=entity_id, action="ADD_PHOTO", actor_id=actor_id,
                     after={"photo_id": row.id, "url": url})  # fmt: skip
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(url)
        raise
    return row


def _clean_caption(caption: str | None) -> str | None:
    caption = clean_single_line(caption)
    return caption[:150] if caption else None


# ---------------- Foto wisata ----------------


def list_destination_photos(db: Session, user: UserOut, destination_id: uuid.UUID) -> list[PhotoAdminOut]:
    ensure_can_manage(db, user, destination_id)
    rows = db.scalars(
        select(DestinationPhoto)
        .where(DestinationPhoto.destination_id == destination_id)
        .order_by(DestinationPhoto.sort_order, DestinationPhoto.id)
    )
    return [PhotoAdminOut.model_validate(p) for p in rows]


def add_destination_photo(
    db: Session, user: UserOut, destination_id: uuid.UUID, upload: UploadFile, caption: str | None, sort_order: int
) -> PhotoAdminOut:
    ensure_can_manage(db, user, destination_id)
    count = db.scalar(
        select(func.count()).select_from(DestinationPhoto).where(DestinationPhoto.destination_id == destination_id)
    )
    if count >= settings.DESTINATION_MAX_PHOTOS:
        raise Conflict(f"Maksimal {settings.DESTINATION_MAX_PHOTOS} foto per wisata")
    row = _store(
        db,
        upload,
        f"destinations/{destination_id}",
        lambda url: DestinationPhoto(
            destination_id=destination_id, url=url, caption=_clean_caption(caption), sort_order=sort_order
        ),
        entity_type="destination",
        entity_id=destination_id,
        actor_id=user.id,
    )
    _invalidate_public_caches()
    return PhotoAdminOut.model_validate(row)


def _destination_photo(db: Session, user: UserOut, destination_id: uuid.UUID, photo_id: int) -> DestinationPhoto:
    ensure_can_manage(db, user, destination_id)
    photo = db.get(DestinationPhoto, photo_id)
    if photo is None or photo.destination_id != destination_id:
        raise NotFound(PHOTO_NOT_FOUND)
    return photo


def update_destination_photo(
    db: Session, user: UserOut, destination_id: uuid.UUID, photo_id: int, payload: PhotoUpdate
) -> PhotoAdminOut:
    photo = _destination_photo(db, user, destination_id, photo_id)
    before = audit.snapshot(photo, ("caption", "sort_order"))
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field == "sort_order" and value is None:
            continue
        setattr(photo, field, value)
    audit.record(db, entity_type="destination", entity_id=destination_id, action="UPDATE_PHOTO", actor_id=user.id,
                 before={"photo_id": photo_id, **before},
                 after={"photo_id": photo_id, **audit.snapshot(photo, ("caption", "sort_order"))})  # fmt: skip
    db.commit()
    _invalidate_public_caches()
    return PhotoAdminOut.model_validate(photo)


def delete_destination_photo(db: Session, user: UserOut, destination_id: uuid.UUID, photo_id: int) -> None:
    photo = _destination_photo(db, user, destination_id, photo_id)
    url = photo.url
    audit.record(db, entity_type="destination", entity_id=destination_id, action="DELETE_PHOTO", actor_id=user.id,
                 before={"photo_id": photo_id, "url": url})  # fmt: skip
    db.delete(photo)
    db.commit()
    get_storage().delete(url)
    _invalidate_public_caches()


# ---------------- Foto usaha ----------------


def add_business_photo(
    db: Session, user: UserOut, business_id: uuid.UUID, upload: UploadFile, caption: str | None, sort_order: int
) -> BusinessPhoto:
    count = db.scalar(select(func.count()).select_from(BusinessPhoto).where(BusinessPhoto.business_id == business_id))
    if count >= settings.BUSINESS_MAX_PHOTOS:
        raise Conflict(f"Maksimal {settings.BUSINESS_MAX_PHOTOS} foto per usaha")
    return _store(
        db,
        upload,
        f"businesses/{business_id}",
        lambda url: BusinessPhoto(business_id=business_id, url=url, caption=_clean_caption(caption), sort_order=sort_order),
        entity_type="business",
        entity_id=business_id,
        actor_id=user.id,
    )


def delete_business_photo(db: Session, user: UserOut, business_id: uuid.UUID, photo_id: int) -> None:
    photo = db.get(BusinessPhoto, photo_id)
    if photo is None or photo.business_id != business_id:
        raise NotFound(PHOTO_NOT_FOUND)
    url = photo.url
    audit.record(db, entity_type="business", entity_id=business_id, action="DELETE_PHOTO", actor_id=user.id,
                 before={"photo_id": photo_id, "url": url})  # fmt: skip
    db.delete(photo)
    db.commit()
    get_storage().delete(url)


def save_upload(upload: UploadFile, folder: str) -> str:
    """Validasi & simpan satu gambar (mis. foto produk). Return URL-nya.
    Pemanggil wajib `get_storage().delete(url)` kalau simpan ke database gagal."""
    data, ext = read_image(upload)
    return get_storage().save(data, ext, folder)
