"""Fitur Admin (SDD 2, 6.1, 8.2, 9.1): data dasar, destinasi, akun & peran, penugasan
Pengelola, dan riwayat audit. Semua perubahan dicatat di audit_logs.
"""

import uuid
from decimal import Decimal

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import RECO_CACHE_NAMESPACE, cache_delete, invalidate_namespace, user_cache_key
from app.core.clock import utc_now
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.security import hash_password
from app.core.token_store import revoke_all_user_tokens
from app.crud import crud_user
from app.models.business import Business
from app.models.destination import Category, DataStatus, Destination, District
from app.models.operations import DestinationManager
from app.models.system import AuditLog, Facility
from app.models.user import User, UserRole
from app.schemas.admin import (
    AuditLogOut,
    CategoryCount,
    CategoryIn,
    CategoryUpdate,
    DestinationCreate,
    DistrictCount,
    ManagerOut,
    NamedItem,
    NameIn,
    UserAdminOut,
    UserCreate,
)
from app.schemas.user import UserOut
from app.services import audit
from app.services.destination_service import SEARCH_CACHE_NAMESPACE
from app.services.pengelola_service import (
    DESTINATION_FIELDS,
    DESTINATION_NOT_FOUND,
    check_master_data,
    get_managed_detail,
)
from app.services.slugs import slugify, unique_slug

SIMILARITY_THRESHOLD = 0.6  # SDD 6.3: cek nama mirip (pg_trgm) sebelum simpan


def _invalidate_public_caches() -> None:
    invalidate_namespace(SEARCH_CACHE_NAMESPACE)
    invalidate_namespace(RECO_CACHE_NAMESPACE)


def _commit(db: Session, conflict_message: str | None = None) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if conflict_message is None:
            raise
        raise Conflict(conflict_message)
    except Exception:
        db.rollback()
        raise


def _flush(db: Session, conflict_message: str) -> None:
    """flush yang mengubah pelanggaran UNIQUE jadi 409."""
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict(conflict_message)


def _page(total: int, rows: list, page: int, per_page: int) -> dict:
    return {"data": rows, "meta": {"page": page, "per_page": per_page, "total": total}}


# ---------------- Kategori ----------------


def _published_count(column):
    return (
        select(column, func.count(Destination.id))
        .where(Destination.status == DataStatus.PUBLISHED)
        .group_by(column)
    )


def list_categories(db: Session) -> list[CategoryCount]:
    counts = dict(db.execute(_published_count(Destination.category_id)).all())
    categories = db.scalars(select(Category).order_by(Category.id))
    return [
        CategoryCount(id=c.id, name=c.name, slug=c.slug, destination_count=counts.get(c.id, 0)) for c in categories
    ]


def _category_out(db: Session, category: Category) -> CategoryCount:
    count = db.scalar(
        select(func.count()).select_from(Destination).where(
            Destination.category_id == category.id, Destination.status == DataStatus.PUBLISHED
        )
    )
    return CategoryCount(id=category.id, name=category.name, slug=category.slug, destination_count=count or 0)


def create_category(db: Session, actor: UserOut, payload: CategoryIn) -> CategoryCount:
    slug = payload.slug or slugify(payload.name, "kategori")
    next_id = (db.scalar(select(func.max(Category.id))) or 0) + 1  # id SMALLINT tanpa sequence
    category = Category(id=next_id, name=payload.name, slug=slug)
    db.add(category)
    _flush(db, "Nama atau slug kategori sudah dipakai")
    audit.record(db, entity_type="category", entity_id=category.id, action="CREATE", actor_id=actor.id,
                 after={"name": category.name, "slug": category.slug})  # fmt: skip
    _commit(db, "Nama atau slug kategori sudah dipakai")
    _invalidate_public_caches()
    return _category_out(db, category)


def update_category(db: Session, actor: UserOut, category_id: int, payload: CategoryUpdate) -> CategoryCount:
    category = db.get(Category, category_id)
    if category is None:
        raise NotFound("Kategori tidak ditemukan")
    before = {"name": category.name, "slug": category.slug}
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is None:
            raise ValidationFailed({field: "Tidak boleh kosong"})
        setattr(category, field, value)
    _flush(db, "Nama atau slug kategori sudah dipakai")
    audit.record(db, entity_type="category", entity_id=category_id, action="UPDATE", actor_id=actor.id,
                 before=before, after={"name": category.name, "slug": category.slug})  # fmt: skip
    _commit(db, "Nama atau slug kategori sudah dipakai")
    _invalidate_public_caches()
    return _category_out(db, category)


def delete_category(db: Session, actor: UserOut, category_id: int) -> None:
    """Kategori yang masih dipakai wisata / usaha tidak bisa dihapus (SDD 5.3: RESTRICT)."""
    category = db.get(Category, category_id)
    if category is None:
        raise NotFound("Kategori tidak ditemukan")
    used = db.scalar(select(func.count()).select_from(Destination).where(Destination.category_id == category_id))
    used += db.scalar(select(func.count()).select_from(Business).where(Business.category_id == category_id))
    if used:
        raise Conflict(f"Kategori masih dipakai {used} wisata / usaha")
    audit.record(db, entity_type="category", entity_id=category_id, action="DELETE", actor_id=actor.id,
                 before={"name": category.name, "slug": category.slug})  # fmt: skip
    db.delete(category)
    _commit(db)
    _invalidate_public_caches()


# ---------------- Kecamatan & fasilitas ----------------


def list_districts(db: Session) -> list[DistrictCount]:
    counts = dict(db.execute(_published_count(Destination.district_id)).all())
    return [
        DistrictCount(id=d.id, name=d.name, destination_count=counts.get(d.id, 0))
        for d in db.scalars(select(District).order_by(District.name))
    ]


def _named_create(db: Session, actor: UserOut, model, entity: str, payload: NameIn, taken: str):
    next_id = (db.scalar(select(func.max(model.id))) or 0) + 1
    item = model(id=next_id, name=payload.name)
    db.add(item)
    _flush(db, taken)
    audit.record(db, entity_type=entity, entity_id=item.id, action="CREATE", actor_id=actor.id,
                 after={"name": item.name})  # fmt: skip
    _commit(db, taken)
    return NamedItem.model_validate(item)


def _named_update(db: Session, actor: UserOut, model, entity: str, item_id: int, payload: NameIn, taken: str):
    item = db.get(model, item_id)
    if item is None:
        raise NotFound("Data tidak ditemukan")
    before = {"name": item.name}
    item.name = payload.name
    _flush(db, taken)
    audit.record(db, entity_type=entity, entity_id=item_id, action="UPDATE", actor_id=actor.id,
                 before=before, after={"name": item.name})  # fmt: skip
    _commit(db, taken)
    _invalidate_public_caches()
    return NamedItem.model_validate(item)


def create_district(db: Session, actor: UserOut, payload: NameIn) -> NamedItem:
    return _named_create(db, actor, District, "district", payload, "Kecamatan sudah ada")


def update_district(db: Session, actor: UserOut, district_id: int, payload: NameIn) -> NamedItem:
    return _named_update(db, actor, District, "district", district_id, payload, "Kecamatan sudah ada")


def delete_district(db: Session, actor: UserOut, district_id: int) -> None:
    district = db.get(District, district_id)
    if district is None:
        raise NotFound("Kecamatan tidak ditemukan")
    used = db.scalar(select(func.count()).select_from(Destination).where(Destination.district_id == district_id))
    if used:
        raise Conflict(f"Kecamatan masih dipakai {used} wisata")
    audit.record(db, entity_type="district", entity_id=district_id, action="DELETE", actor_id=actor.id,
                 before={"name": district.name})  # fmt: skip
    db.delete(district)
    _commit(db)


def list_facilities(db: Session) -> list[NamedItem]:
    return [NamedItem.model_validate(f) for f in db.scalars(select(Facility).order_by(Facility.name))]


def create_facility(db: Session, actor: UserOut, payload: NameIn) -> NamedItem:
    if len(payload.name) > 50:
        raise ValidationFailed({"name": "Maksimal 50 karakter"})
    return _named_create(db, actor, Facility, "facility", payload, "Fasilitas sudah ada")


def update_facility(db: Session, actor: UserOut, facility_id: int, payload: NameIn) -> NamedItem:
    if len(payload.name) > 50:
        raise ValidationFailed({"name": "Maksimal 50 karakter"})
    return _named_update(db, actor, Facility, "facility", facility_id, payload, "Fasilitas sudah ada")


def delete_facility(db: Session, actor: UserOut, facility_id: int) -> None:
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise NotFound("Fasilitas tidak ditemukan")
    audit.record(db, entity_type="facility", entity_id=facility_id, action="DELETE", actor_id=actor.id,
                 before={"name": facility.name})  # fmt: skip
    db.delete(facility)
    _commit(db)


# ---------------- Destinasi ----------------


def _similar_names(db: Session, name: str) -> list[str]:
    alive = Destination.deleted_at.is_(None)
    if db.get_bind().dialect.name == "postgresql":
        stmt = (
            select(Destination.name)
            .where(alive, func.similarity(Destination.name, name) > SIMILARITY_THRESHOLD)
            .order_by(func.similarity(Destination.name, name).desc())
            .limit(5)
        )
    else:  # SQLite (test): nama sama persis tanpa beda huruf besar/kecil
        stmt = select(Destination.name).where(alive, func.lower(Destination.name) == name.lower()).limit(5)
    return list(db.scalars(stmt))


def create_destination(db: Session, actor: UserOut, payload: DestinationCreate):
    data = payload.model_dump(exclude={"force", "slug"})
    price_min, price_max = data.get("price_min"), data.get("price_max")
    if price_min is not None and price_max is not None and price_max < price_min:
        raise ValidationFailed({"price_max": "Harga maksimum tidak boleh lebih kecil dari harga minimum"})
    check_master_data(db, data["category_id"], data["district_id"])
    if not payload.force:
        similar = _similar_names(db, data["name"])
        if similar:
            raise Conflict(
                "Sudah ada wisata dengan nama mirip. Kirim force=true kalau memang berbeda",
                details={"name": "Mirip dengan: " + ", ".join(similar)},
            )
    slug = payload.slug or unique_slug(db, Destination.slug, slugify(data["name"], "wisata"), 170)
    if payload.slug and db.scalar(select(Destination.id).where(Destination.slug == payload.slug)):
        raise ValidationFailed({"slug": "Slug sudah dipakai"})

    for coord in ("lat", "lng"):
        if data.get(coord) is not None:
            data[coord] = Decimal(str(round(data[coord], 6)))
    data["facilities"] = data.get("facilities") or []
    destination = Destination(**data, slug=slug, created_by=actor.id, updated_by=actor.id)
    db.add(destination)
    _flush(db, "Sudah ada wisata dengan nama dan alamat yang sama")
    audit.record(db, entity_type="destination", entity_id=destination.id, action="CREATE", actor_id=actor.id,
                 after=audit.snapshot(destination, DESTINATION_FIELDS))  # fmt: skip
    _commit(db, "Sudah ada wisata dengan nama dan alamat yang sama")
    _invalidate_public_caches()
    return get_managed_detail(db, actor, destination.id)


def delete_destination(db: Session, actor: UserOut, destination_id: uuid.UUID) -> None:
    """Soft delete (SDD 5.3): status jadi DRAFT + deleted_at. Rating & riwayat tetap ada."""
    destination = db.get(Destination, destination_id)
    if destination is None:
        raise NotFound(DESTINATION_NOT_FOUND)
    if destination.deleted_at is not None:
        return
    before = {"status": destination.status.value, "deleted_at": None}
    destination.status = DataStatus.DRAFT
    destination.deleted_at = utc_now()
    destination.updated_by = actor.id
    audit.record(db, entity_type="destination", entity_id=destination_id, action="DELETE", actor_id=actor.id,
                 before=before, after={"status": "DRAFT", "deleted_at": audit.to_json(destination.deleted_at)})  # fmt: skip
    _commit(db)
    _invalidate_public_caches()


def restore_destination(db: Session, actor: UserOut, destination_id: uuid.UUID):
    """Pulihkan wisata yang dihapus. Status tetap DRAFT sampai Admin menerbitkannya lagi."""
    destination = db.get(Destination, destination_id)
    if destination is None:
        raise NotFound(DESTINATION_NOT_FOUND)
    if destination.deleted_at is not None:
        audit.record(db, entity_type="destination", entity_id=destination_id, action="RESTORE",
                     actor_id=actor.id, before={"deleted_at": audit.to_json(destination.deleted_at)},
                     after={"deleted_at": None})  # fmt: skip
        destination.deleted_at = None
        destination.updated_by = actor.id
        _commit(db)
    return get_managed_detail(db, actor, destination_id)


# ---------------- Penugasan Pengelola ----------------


def _require_destination(db: Session, destination_id: uuid.UUID) -> Destination:
    destination = db.get(Destination, destination_id)
    if destination is None:
        raise NotFound(DESTINATION_NOT_FOUND)
    return destination


def list_managers(db: Session, destination_id: uuid.UUID) -> list[ManagerOut]:
    _require_destination(db, destination_id)
    users = db.scalars(
        select(User)
        .join(DestinationManager, DestinationManager.user_id == User.id)
        .where(DestinationManager.destination_id == destination_id)
        .order_by(User.name)
    )
    return [ManagerOut.model_validate(u) for u in users]


def assign_manager(db: Session, actor: UserOut, destination_id: uuid.UUID, user_id: uuid.UUID) -> list[ManagerOut]:
    _require_destination(db, destination_id)
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("Akun tidak ditemukan")
    if user.role != UserRole.PENGELOLA:
        raise ValidationFailed({"user_id": "Akun ini bukan Pengelola"})
    exists = db.get(DestinationManager, (user_id, destination_id))
    if exists is None:
        db.add(DestinationManager(user_id=user_id, destination_id=destination_id))
        audit.record(db, entity_type="destination", entity_id=destination_id, action="ASSIGN_MANAGER",
                     actor_id=actor.id, after={"manager_id": str(user_id)})  # fmt: skip
        _commit(db)
    return list_managers(db, destination_id)


def unassign_manager(db: Session, actor: UserOut, destination_id: uuid.UUID, user_id: uuid.UUID) -> list[ManagerOut]:
    _require_destination(db, destination_id)
    link = db.get(DestinationManager, (user_id, destination_id))
    if link is not None:
        db.delete(link)
        audit.record(db, entity_type="destination", entity_id=destination_id, action="UNASSIGN_MANAGER",
                     actor_id=actor.id, before={"manager_id": str(user_id)})  # fmt: skip
        _commit(db)
    return list_managers(db, destination_id)


# ---------------- Akun & peran ----------------


def list_users(db: Session, role: UserRole | None, q: str | None, *, page: int, per_page: int) -> dict:
    conditions = []
    if role is not None:
        conditions.append(User.role == role)
    if q:
        pattern = f"%{q.strip().lower()}%"
        conditions.append(or_(func.lower(User.name).like(pattern), func.lower(User.email).like(pattern)))
    total = db.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
    users = db.scalars(
        select(User).where(*conditions).order_by(User.created_at.desc(), User.id)
        .offset((page - 1) * per_page).limit(per_page)
    )  # fmt: skip
    return _page(total, [UserAdminOut.model_validate(u) for u in users], page, per_page)


def create_user(db: Session, actor: UserOut, payload: UserCreate) -> UserAdminOut:
    if crud_user.get_by_email(db, payload.email):
        raise Conflict("Email sudah terdaftar")
    user = User(
        name=payload.name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    _flush(db, "Email sudah terdaftar")
    audit.record(db, entity_type="user", entity_id=user.id, action="CREATE", actor_id=actor.id,
                 after={"email": user.email, "role": user.role.value})  # fmt: skip
    _commit(db, "Email sudah terdaftar")
    db.refresh(user)
    return UserAdminOut.model_validate(user)


def _target_user(db: Session, actor: UserOut, user_id: uuid.UUID) -> User:
    if user_id == actor.id:
        raise Conflict("Tidak bisa mengubah peran / status akun sendiri")
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("Akun tidak ditemukan")
    return user


def _after_account_change(user_id: uuid.UUID) -> None:
    cache_delete(user_cache_key(user_id))
    revoke_all_user_tokens(user_id)  # sesi lama berakhir, peran baru berlaku saat login ulang


def change_role(db: Session, actor: UserOut, user_id: uuid.UUID, role: UserRole) -> UserAdminOut:
    user = _target_user(db, actor, user_id)
    before = user.role.value
    if user.role != role:
        user.role = role
        if role != UserRole.PENGELOLA:  # penugasan wisata tidak berlaku lagi
            db.execute(delete(DestinationManager).where(DestinationManager.user_id == user_id))
        audit.record(db, entity_type="user", entity_id=user_id, action="ROLE_CHANGE", actor_id=actor.id,
                     before={"role": before}, after={"role": role.value})  # fmt: skip
        _commit(db)
        _after_account_change(user_id)
    return UserAdminOut.model_validate(user)


def set_active(db: Session, actor: UserOut, user_id: uuid.UUID, is_active: bool) -> UserAdminOut:
    user = _target_user(db, actor, user_id)
    if user.is_active != is_active:
        audit.record(db, entity_type="user", entity_id=user_id, action="UPDATE", actor_id=actor.id,
                     before={"is_active": user.is_active}, after={"is_active": is_active})  # fmt: skip
        user.is_active = is_active
        _commit(db)
        _after_account_change(user_id)
    return UserAdminOut.model_validate(user)


# ---------------- Audit ----------------


def list_audit_logs(
    db: Session,
    *,
    entity_type: str | None,
    entity_id: str | None,
    actor_id: uuid.UUID | None,
    page: int,
    per_page: int,
) -> dict:
    conditions = []
    if entity_type:
        conditions.append(AuditLog.entity_type == entity_type)
    if entity_id:
        conditions.append(AuditLog.entity_id == entity_id)
    if actor_id:
        conditions.append(AuditLog.actor_id == actor_id)
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = db.execute(
        select(AuditLog, User.name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    data = []
    for log, actor_name in rows:
        item = AuditLogOut.model_validate(log)
        item.actor_name = actor_name
        data.append(item)
    return _page(total, data, page, per_page)
