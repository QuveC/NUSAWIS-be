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
from app.models.destination import Destination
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
#
# Foto wisata disimpan di kolom destinations.photos (JSON array [{"url", "caption"}]).
# Urutan array = urutan tampil, foto pertama = sampul. `id` foto = posisinya di array
# (0, 1, 2, ...), jadi bisa bergeser setelah foto lain dihapus atau dipindah.


def _photos(destination) -> list[dict]:
    return [dict(p) for p in (destination.photos or []) if isinstance(p, dict)]


def _photo_out(photos: list[dict]) -> list[PhotoAdminOut]:
    return [
        PhotoAdminOut(id=i, url=p.get("url", ""), caption=p.get("caption"), sort_order=i) for i, p in enumerate(photos)
    ]


def _destination(db: Session, user: UserOut, destination_id: uuid.UUID) -> Destination:
    ensure_can_manage(db, user, destination_id)
    destination = db.get(Destination, destination_id, populate_existing=True)
    if destination is None:
        raise NotFound("Destinasi tidak ditemukan")
    return destination


def list_destination_photos(db: Session, user: UserOut, destination_id: uuid.UUID) -> list[PhotoAdminOut]:
    return _photo_out(_photos(_destination(db, user, destination_id)))


def add_destination_photo(
    db: Session,
    user: UserOut,
    destination_id: uuid.UUID,
    upload: UploadFile,
    caption: str | None,
    sort_order: int | None,
) -> PhotoAdminOut:
    """Tambah foto. sort_order kosong = paling belakang; 0 = jadi sampul."""
    destination = _destination(db, user, destination_id)
    photos = _photos(destination)
    if len(photos) >= settings.DESTINATION_MAX_PHOTOS:
        raise Conflict(f"Maksimal {settings.DESTINATION_MAX_PHOTOS} foto per wisata")
    data, ext = read_image(upload)
    storage = get_storage()
    url = storage.save(data, ext, f"destinations/{destination_id}")
    position = len(photos) if sort_order is None else min(sort_order, len(photos))
    try:
        photo = {"url": url}
        if _clean_caption(caption):
            photo["caption"] = _clean_caption(caption)
        photos.insert(position, photo)
        destination.photos = photos  # tetapkan list baru supaya perubahan JSON tersimpan
        audit.record(db, entity_type="destination", entity_id=destination_id, action="ADD_PHOTO", actor_id=user.id,
                     after={"position": position, "url": url})  # fmt: skip
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(url)
        raise
    _invalidate_public_caches()
    return _photo_out(photos)[position]


def _photo_index(photos: list[dict], photo_id: int) -> int:
    if not 0 <= photo_id < len(photos):
        raise NotFound(PHOTO_NOT_FOUND)
    return photo_id


def update_destination_photo(
    db: Session, user: UserOut, destination_id: uuid.UUID, photo_id: int, payload: PhotoUpdate
) -> PhotoAdminOut:
    """Ubah keterangan, dan/atau pindahkan foto ke posisi `sort_order` (0 = sampul)."""
    destination = _destination(db, user, destination_id)
    photos = _photos(destination)
    index = _photo_index(photos, photo_id)
    before = {"position": index, "caption": photos[index].get("caption")}
    changes = payload.model_dump(exclude_unset=True)
    photo = photos.pop(index)
    if "caption" in changes:
        if changes["caption"]:
            photo["caption"] = changes["caption"]
        else:
            photo.pop("caption", None)
    target = index if changes.get("sort_order") is None else min(changes["sort_order"], len(photos))
    photos.insert(target, photo)
    destination.photos = photos
    audit.record(db, entity_type="destination", entity_id=destination_id, action="UPDATE_PHOTO", actor_id=user.id,
                 before=before, after={"position": target, "caption": photo.get("caption")})  # fmt: skip
    db.commit()
    _invalidate_public_caches()
    return _photo_out(photos)[target]


def delete_destination_photo(db: Session, user: UserOut, destination_id: uuid.UUID, photo_id: int) -> None:
    destination = _destination(db, user, destination_id)
    photos = _photos(destination)
    removed = photos.pop(_photo_index(photos, photo_id))
    destination.photos = photos
    audit.record(db, entity_type="destination", entity_id=destination_id, action="DELETE_PHOTO", actor_id=user.id,
                 before={"position": photo_id, "url": removed.get("url")})  # fmt: skip
    db.commit()
    get_storage().delete(removed.get("url"))  # URL luar (mis. hasil scraping) diabaikan storage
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
