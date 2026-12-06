"""Fitur Admin: data dasar, destinasi, penugasan Pengelola, akun & peran, ambang keramaian, audit."""

import uuid

import pytest
from sqlalchemy import select

from app.models.destination import CrowdLevel, CrowdStatus, DataStatus, Destination
from app.models.operations import DestinationManager
from app.models.system import AuditLog
from app.models.user import User, UserRole
from tests.helpers import API, auth_headers, error_of, login, seed_destinations, set_crowd

NEW_DESTINATION = {
    "name": "Air Terjun Baru",
    "category_id": 1,
    "district_id": 2,
    "address": "Jl. Air Terjun No. 1",
    "price_min": 5_000,
    "price_max": 10_000,
    "facilities": ["Parkir"],
    "capacity": 200,
}


@pytest.fixture()
def admin(client, db_session):
    seed_destinations(db_session)
    return auth_headers(client, "admin@example.com", role=UserRole.ADMIN, db=db_session)


def user_id(db, email):
    return db.scalar(select(User.id).where(User.email == email))


def audit_actions(db, entity_type):
    db.expire_all()
    return [a.action for a in db.scalars(select(AuditLog).where(AuditLog.entity_type == entity_type).order_by(AuditLog.id))]


# ---------------- Akses ----------------


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", "/categories"),
        ("post", "/districts"),
        ("post", "/facilities"),
        ("post", "/destinations"),
        ("get", "/users"),
        ("get", "/audit-logs"),
        ("put", "/settings/crowd-thresholds"),
    ],
)
def test_admin_only(client, db_session, method, path):
    seed_destinations(db_session)
    pengelola = auth_headers(client, "p@example.com", role=UserRole.PENGELOLA, db=db_session)
    response = getattr(client, method)(f"{API}{path}", headers=pengelola, **({} if method == "get" else {"json": {}}))
    assert response.status_code == 403
    assert getattr(client, method)(f"{API}{path}", **({} if method == "get" else {"json": {}})).status_code == 401


# ---------------- Data dasar ----------------


def test_categories_crud_and_restrict(client, db_session, admin):
    listing = client.get(f"{API}/categories").json()  # publik
    assert [(c["id"], c["destination_count"]) for c in listing] == [(1, 15), (2, 10), (3, 0)]

    created = client.post(f"{API}/categories", json={"name": "Jasa Pemandu"}, headers=admin)
    assert created.status_code == 201
    assert created.json() == {"id": 4, "name": "Jasa Pemandu", "slug": "jasa-pemandu", "destination_count": 0}
    duplicate = client.post(f"{API}/categories", json={"name": "Jasa Pemandu"}, headers=admin)
    assert duplicate.status_code == 409

    renamed = client.patch(f"{API}/categories/4", json={"name": "Pemandu Wisata"}, headers=admin).json()
    assert renamed["name"] == "Pemandu Wisata" and renamed["slug"] == "jasa-pemandu"
    assert client.patch(f"{API}/categories/4", json={"slug": "Bukan Slug"}, headers=admin).status_code == 422

    in_use = client.delete(f"{API}/categories/1", headers=admin)
    assert in_use.status_code == 409 and "masih dipakai" in error_of(in_use)["message"]
    assert client.delete(f"{API}/categories/4", headers=admin).status_code == 204
    assert client.delete(f"{API}/categories/4", headers=admin).status_code == 404
    assert audit_actions(db_session, "category") == ["CREATE", "UPDATE", "DELETE"]


def test_districts_and_facilities(client, db_session, admin):
    assert [d["name"] for d in client.get(f"{API}/districts").json()] == ["Kuta", "Ubud"]
    new = client.post(f"{API}/districts", json={"name": "Sanur"}, headers=admin).json()
    assert client.patch(f"{API}/districts/{new['id']}", json={"name": "Sanur Kaja"}, headers=admin).json()["name"] == "Sanur Kaja"
    assert client.delete(f"{API}/districts/1", headers=admin).status_code == 409  # dipakai wisata
    assert client.delete(f"{API}/districts/{new['id']}", headers=admin).status_code == 204

    for name in ("Toilet", "Parkir"):
        assert client.post(f"{API}/facilities", json={"name": name}, headers=admin).status_code == 201
    assert client.post(f"{API}/facilities", json={"name": "Parkir"}, headers=admin).status_code == 409
    assert [f["name"] for f in client.get(f"{API}/facilities").json()] == ["Parkir", "Toilet"]
    assert client.post(f"{API}/facilities", json={"name": "<b>"}, headers=admin).status_code == 422


def test_crowd_thresholds(client, db_session, admin):
    assert client.get(f"{API}/settings/crowd-thresholds").json() == {"sedang": 0.4, "ramai": 0.75}
    dest = db_session.scalar(select(Destination).where(Destination.slug == "wisata-00"))
    set_crowd(db_session, dest, CrowdLevel.SEDANG, 50)  # 50 / 100

    bad = client.put(f"{API}/settings/crowd-thresholds", json={"sedang": 0.8, "ramai": 0.5}, headers=admin)
    assert bad.status_code == 422
    response = client.put(f"{API}/settings/crowd-thresholds", json={"sedang": 0.2, "ramai": 0.45}, headers=admin)
    assert response.json() == {"sedang": 0.2, "ramai": 0.45}
    db_session.expire_all()
    assert db_session.get(CrowdStatus, dest.id).level == CrowdLevel.RAMAI  # dihitung ulang
    assert client.get(f"{API}/destinations/{dest.slug}").json()["crowd"]["level"] == "RAMAI"

    # Input pengunjung berikutnya memakai ambang baru
    db_session.add(DestinationManager(user_id=user_id(db_session, "admin@example.com"), destination_id=dest.id))
    db_session.commit()
    crowd = client.post(
        f"{API}/destinations/{dest.id}/visitor-logs", json={"type": "IN", "count": 30}, headers=admin
    ).json()["crowd"]
    assert crowd["level"] == "SEDANG"  # 0.30: di antara 0.2 dan 0.45


# ---------------- Destinasi ----------------


def test_create_destination(client, db_session, admin):
    response = client.post(f"{API}/destinations", json=NEW_DESTINATION, headers=admin)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["slug"] == "air-terjun-baru" and body["status"] == "DRAFT"
    assert body["category"]["id"] == 1 and body["district"]["id"] == 2
    assert client.get(f"{API}/destinations/air-terjun-baru").status_code == 404  # DRAFT belum publik

    # Nama mirip -> 409, force -> slug unik otomatis
    similar = client.post(
        f"{API}/destinations", json=NEW_DESTINATION | {"name": "air terjun baru", "address": "Jl. Lain"}, headers=admin
    )
    assert similar.status_code == 409
    assert error_of(similar)["details"] == {"name": "Mirip dengan: Air Terjun Baru"}
    forced = client.post(
        f"{API}/destinations",
        json=NEW_DESTINATION | {"name": "Air Terjun Baru", "address": "Jl. Lain", "force": True},
        headers=admin,
    )
    assert forced.status_code == 201 and forced.json()["slug"] == "air-terjun-baru-2"

    # Nama + alamat sama persis -> 409 walaupun force
    same = client.post(f"{API}/destinations", json=NEW_DESTINATION | {"force": True}, headers=admin)
    assert same.status_code == 409

    # Terbitkan
    published = client.patch(f"{API}/destinations/{body['id']}", json={"status": "PUBLISHED"}, headers=admin)
    assert published.json()["status"] == "PUBLISHED"
    assert client.get(f"{API}/destinations/air-terjun-baru").status_code == 200
    assert audit_actions(db_session, "destination")[:2] == ["CREATE", "CREATE"]


@pytest.mark.parametrize(
    "change, field",
    [
        ({"category_id": 99}, "category_id"),
        ({"district_id": 99}, "district_id"),
        ({"price_max": 1}, "price_max"),
        ({"slug": "Bukan Slug"}, "slug"),
        ({"name": None}, "name"),
        ({"address": "  "}, "address"),
    ],
)
def test_create_destination_validation(client, admin, change, field):
    response = client.post(f"{API}/destinations", json=NEW_DESTINATION | change, headers=admin)
    assert response.status_code == 422
    assert field in error_of(response)["details"]


def test_admin_updates_admin_only_fields(client, db_session, admin):
    dest = db_session.scalar(select(Destination).where(Destination.slug == "wisata-00"))
    response = client.patch(
        f"{API}/destinations/{dest.id}",
        json={"name": "Pantai Batu Bolong Indah", "category_id": 2, "status": "VERIFIED", "attributes": {"ombak": "tinggi"}},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["name"], body["category"]["id"], body["status"]) == ("Pantai Batu Bolong Indah", 2, "VERIFIED")
    assert body["slug"] == "wisata-00"  # slug tetap supaya URL lama tidak rusak
    assert client.get(f"{API}/destinations/wisata-00").status_code == 404  # tidak PUBLISHED lagi

    log = db_session.scalars(select(AuditLog).where(AuditLog.entity_type == "destination")).first()
    assert log.diff["status"] == {"old": "PUBLISHED", "new": "VERIFIED"}
    assert log.diff["name"]["new"] == "Pantai Batu Bolong Indah"


def test_soft_delete_and_restore(client, db_session, admin):
    dest = db_session.scalar(select(Destination).where(Destination.slug == "wisata-00"))
    assert client.delete(f"{API}/destinations/{dest.id}", headers=admin).status_code == 204
    assert client.delete(f"{API}/destinations/{dest.id}", headers=admin).status_code == 204  # idempoten
    assert client.get(f"{API}/destinations/wisata-00").status_code == 404
    assert "wisata-00" not in [d["slug"] for d in client.get(f"{API}/destinations", params={"per_page": 50}).json()["data"]]

    db_session.expire_all()
    row = db_session.get(Destination, dest.id)
    assert row is not None and row.status == DataStatus.DRAFT and row.deleted_at is not None  # data tetap ada

    listing = client.get(f"{API}/dashboard/destinations", params={"per_page": 50}, headers=admin).json()
    assert "wisata-00" not in [d["slug"] for d in listing["data"]]
    deleted = client.get(
        f"{API}/dashboard/destinations", params={"include_deleted": True, "q": "batu bolong"}, headers=admin
    ).json()["data"]
    assert [d["slug"] for d in deleted] == ["wisata-00"] and deleted[0]["deleted_at"] is not None

    blocked = client.patch(f"{API}/destinations/{dest.id}", json={"status": "PUBLISHED"}, headers=admin)
    assert blocked.status_code == 409
    restored = client.post(f"{API}/destinations/{dest.id}/restore", headers=admin).json()
    assert restored["deleted_at"] is None and restored["status"] == "DRAFT"
    assert client.patch(f"{API}/destinations/{dest.id}", json={"status": "PUBLISHED"}, headers=admin).status_code == 200
    assert client.get(f"{API}/destinations/wisata-00").status_code == 200
    assert audit_actions(db_session, "destination") == ["DELETE", "RESTORE", "UPDATE"]


def test_admin_list_filters(client, db_session, admin):
    drafts = client.get(f"{API}/dashboard/destinations", params={"status": "DRAFT"}, headers=admin).json()
    assert [d["slug"] for d in drafts["data"]] == ["pantai-rahasia"]
    warung = client.get(f"{API}/dashboard/destinations", params={"q": "warung"}, headers=admin).json()
    assert warung["meta"]["total"] == 10


# ---------------- Penugasan Pengelola ----------------


def test_assign_and_unassign_manager(client, db_session, admin):
    dest = db_session.scalar(select(Destination).where(Destination.slug == "wisata-03"))
    pengelola = auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db_session)
    pid = user_id(db_session, "pengelola@example.com")
    path = f"{API}/destinations/{dest.id}/managers"

    assert client.get(f"{API}/dashboard/destinations/{dest.id}", headers=pengelola).status_code == 404
    for _ in range(2):  # idempoten
        managers = client.put(f"{path}/{pid}", headers=admin).json()
    assert [m["email"] for m in managers] == ["pengelola@example.com"]
    assert client.get(f"{API}/dashboard/destinations/{dest.id}", headers=pengelola).status_code == 200

    auth_headers(client, "biasa@example.com")
    not_pengelola = client.put(f"{path}/{user_id(db_session, 'biasa@example.com')}", headers=admin)
    assert not_pengelola.status_code == 422
    assert client.put(f"{path}/{uuid.uuid4()}", headers=admin).status_code == 404

    assert client.delete(f"{path}/{pid}", headers=admin).json() == []
    assert client.get(f"{API}/dashboard/destinations/{dest.id}", headers=pengelola).status_code == 404


# ---------------- Akun & peran ----------------


def test_list_and_create_users(client, db_session, admin):
    response = client.post(
        f"{API}/users",
        json={"name": "Pengelola Baru", "email": "Baru@Example.com", "password": "Rahasia#123", "role": "PENGELOLA"},
        headers=admin,
    )
    assert response.status_code == 201
    assert response.json()["email"] == "baru@example.com" and response.json()["role"] == "PENGELOLA"
    assert login(client, "baru@example.com").status_code == 200
    client.cookies.clear()
    duplicate = client.post(
        f"{API}/users",
        json={"name": "Lagi", "email": "baru@example.com", "password": "Rahasia#123"},
        headers=admin,
    )
    assert duplicate.status_code == 409
    weak = client.post(f"{API}/users", json={"name": "Lemah", "email": "x@example.com", "password": "lemah"}, headers=admin)
    assert weak.status_code == 422

    pengelola = client.get(f"{API}/users", params={"role": "PENGELOLA"}, headers=admin).json()
    assert [u["email"] for u in pengelola["data"]] == ["baru@example.com"]
    assert client.get(f"{API}/users", params={"q": "ADMIN@"}, headers=admin).json()["meta"]["total"] == 1


def test_change_role_revokes_sessions_and_assignments(client, db_session, admin):
    dest = db_session.scalar(select(Destination).where(Destination.slug == "wisata-03"))
    old_session = auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db_session)
    pid = user_id(db_session, "pengelola@example.com")
    client.put(f"{API}/destinations/{dest.id}/managers/{pid}", headers=admin)

    response = client.patch(f"{API}/users/{pid}/role", json={"role": "USER"}, headers=admin)
    assert response.status_code == 200 and response.json()["role"] == "USER"
    assert client.get(f"{API}/users/me", headers=old_session).status_code == 401  # sesi lama dicabut
    db_session.expire_all()
    assert db_session.scalars(select(DestinationManager)).all() == []

    me = user_id(db_session, "admin@example.com")
    assert client.patch(f"{API}/users/{me}/role", json={"role": "USER"}, headers=admin).status_code == 409
    assert client.patch(f"{API}/users/{uuid.uuid4()}/role", json={"role": "USER"}, headers=admin).status_code == 404
    assert client.patch(f"{API}/users/{pid}/role", json={"role": "SUPER"}, headers=admin).status_code == 422


def test_deactivate_user(client, db_session, admin):
    user_headers = auth_headers(client, "budi@example.com")
    bid = user_id(db_session, "budi@example.com")
    assert client.patch(f"{API}/users/{bid}/active", json={"is_active": False}, headers=admin).json()["is_active"] is False
    assert client.get(f"{API}/users/me", headers=user_headers).status_code == 401
    assert login(client, "budi@example.com").status_code == 403  # akun tidak aktif
    client.cookies.clear()
    client.patch(f"{API}/users/{bid}/active", json={"is_active": True}, headers=admin)
    assert login(client, "budi@example.com").status_code == 200


# ---------------- Audit ----------------


def test_audit_log_listing(client, db_session, admin):
    client.post(f"{API}/categories", json={"name": "Transportasi"}, headers=admin)
    dest = db_session.scalar(select(Destination).where(Destination.slug == "wisata-01"))
    client.patch(f"{API}/destinations/{dest.id}", json={"contact": "0812 0000 1111"}, headers=admin)
    client.patch(f"{API}/destinations/{dest.id}", json={"contact": "0812 0000 1111"}, headers=admin)  # tanpa perubahan

    logs = client.get(f"{API}/audit-logs", headers=admin).json()
    assert logs["meta"]["total"] == 2
    latest = logs["data"][0]
    assert (latest["entity_type"], latest["action"], latest["actor_name"]) == ("destination", "UPDATE", "Tester")
    assert latest["diff"] == {"contact": {"old": None, "new": "0812 0000 1111"}}

    filtered = client.get(
        f"{API}/audit-logs", params={"entity_type": "destination", "entity_id": str(dest.id)}, headers=admin
    ).json()
    assert filtered["meta"]["total"] == 1
