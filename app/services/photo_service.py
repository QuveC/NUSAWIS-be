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
from app.crud import crud_operations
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
#
# Satu foto = satu baris destination_photos (sql/001). `id` foto = id baris, jadi tidak berubah
# walau foto lain dihapus atau dipindah. `sort_order` = posisi tampil (0, 1, 2, ...), 0 = sampul.


def _photo_rows(db: Session, destination_id: uuid.UUID) -> list[DestinationPhoto]:
    """Foto satu destinasi sesuai urutan tampil."""
    return list(
        db.scalars(
            select(DestinationPhoto)
            .where(DestinationPhoto.destination_id == destination_id)
            .order_by(DestinationPhoto.sort_order, DestinationPhoto.id)
        )
    )


def _locked_photo_rows(db: Session, user: UserOut, destination_id: uuid.UUID) -> list[DestinationPhoto]:
    """Untuk perubahan: baris destinasi dikunci supaya batas jumlah & urutan tidak kacau
    kalau dua orang mengubah foto wisata yang sama bersamaan."""
    ensure_can_manage(db, user, destination_id)
    crud_operations.lock_destination(db, destination_id)
    return _photo_rows(db, destination_id)


def _renumber(rows: list[DestinationPhoto]) -> None:
    """Rapikan sort_order jadi 0, 1, 2, ... sesuai urutan di list."""
    for position, row in enumerate(rows):
        row.sort_order = position


def _photo_index(rows: list[DestinationPhoto], photo_id: int) -> int:
    for index, row in enumerate(rows):
        if row.id == photo_id:
            return index
    raise NotFound(PHOTO_NOT_FOUND)


def _photo_out(row: DestinationPhoto, position: int) -> PhotoAdminOut:
    return PhotoAdminOut(id=row.id, url=row.url, caption=row.caption, sort_order=position)


def list_destination_photos(db: Session, user: UserOut, destination_id: uuid.UUID) -> list[PhotoAdminOut]:
    ensure_can_manage(db, user, destination_id)
    return [_photo_out(row, position) for position, row in enumerate(_photo_rows(db, destination_id))]


def add_destination_photo(
    db: Session,
    user: UserOut,
    destination_id: uuid.UUID,
    upload: UploadFile,
    caption: str | None,
    sort_order: int | None,
) -> PhotoAdminOut:
    """Tambah foto. sort_order kosong = paling belakang; 0 = jadi sampul."""
    rows = _locked_photo_rows(db, user, destination_id)
    if len(rows) >= settings.DESTINATION_MAX_PHOTOS:
        raise Conflict(f"Maksimal {settings.DESTINATION_MAX_PHOTOS} foto per wisata")
    position = len(rows) if sort_order is None else min(sort_order, len(rows))

    def build_row(url: str) -> DestinationPhoto:
        row = DestinationPhoto(destination_id=destination_id, url=url, caption=_clean_caption(caption))
        rows.insert(position, row)
        _renumber(rows)  # ikut di transaksi yang sama dengan simpan foto baru
        return row

    row = _store(
        db,
        upload,
        f"destinations/{destination_id}",
        build_row,
        entity_type="destination",
        entity_id=destination_id,
        actor_id=user.id,
    )
    _invalidate_public_caches()
    return _photo_out(row, position)


def update_destination_photo(
    db: Session, user: UserOut, destination_id: uuid.UUID, photo_id: int, payload: PhotoUpdate
) -> PhotoAdminOut:
    """Ubah keterangan, dan/atau pindahkan foto ke posisi `sort_order` (0 = sampul)."""
    rows = _locked_photo_rows(db, user, destination_id)
    index = _photo_index(rows, photo_id)
    row = rows.pop(index)
    before = {"photo_id": photo_id, "caption": row.caption, "sort_order": index}
    changes = payload.model_dump(exclude_unset=True)
    if "caption" in changes:
        row.caption = changes["caption"] or None
    target = index if changes.get("sort_order") is None else min(changes["sort_order"], len(rows))
    rows.insert(target, row)
    _renumber(rows)
    audit.record(db, entity_type="destination", entity_id=destination_id, action="UPDATE_PHOTO", actor_id=user.id,
                 before=before, after={"photo_id": photo_id, "caption": row.caption, "sort_order": target})  # fmt: skip
    db.commit()
    _invalidate_public_caches()
    return _photo_out(row, target)


def delete_destination_photo(db: Session, user: UserOut, destination_id: uuid.UUID, photo_id: int) -> None:
    rows = _locked_photo_rows(db, user, destination_id)
    row = rows.pop(_photo_index(rows, photo_id))
    url = row.url
    audit.record(db, entity_type="destination", entity_id=destination_id, action="DELETE_PHOTO", actor_id=user.id,
                 before={"photo_id": photo_id, "url": url})  # fmt: skip
    db.delete(row)
    _renumber(rows)
    db.commit()
    get_storage().delete(url)  # URL luar (mis. hasil scraping) diabaikan storage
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
