"""PUT, DELETE /me/favorites/:id."""

import uuid

from sqlalchemy import func, select

from app.models.destination import DataStatus
from app.models.favorite import Favorite
from app.models.user import UserRole
from tests.helpers import API, auth_headers, error_of, seed_destinations

URL = f"{API}/me/favorites"


def favorite_rows(db) -> int:
    return db.scalar(select(func.count()).select_from(Favorite))


def test_requires_login_and_user_role(client, db_session):
    dest = seed_destinations(db_session)[0]
    assert client.put(f"{URL}/{dest.id}").status_code == 401
    assert client.delete(f"{URL}/{dest.id}").status_code == 401

    headers = auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db_session)
    assert client.put(f"{URL}/{dest.id}", headers=headers).status_code == 403


def test_add_and_remove_are_idempotent(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = auth_headers(client)

    for _ in range(2):  # PUT kedua tidak membuat duplikat
        r = client.put(f"{URL}/{dest.id}", headers=headers)
        assert r.status_code == 200
        assert r.json() == {"destination_id": str(dest.id), "is_favorite": True}
    assert favorite_rows(db_session) == 1

    for _ in range(2):  # DELETE kedua tetap sukses
        r = client.delete(f"{URL}/{dest.id}", headers=headers)
        assert r.status_code == 200 and r.json()["is_favorite"] is False
    assert favorite_rows(db_session) == 0


def test_favorites_are_per_user(client, db_session):
    dest = seed_destinations(db_session)[0]
    budi = auth_headers(client, "budi@example.com")
    sari = auth_headers(client, "sari@example.com")
    client.put(f"{URL}/{dest.id}", headers=budi)
    client.delete(f"{URL}/{dest.id}", headers=sari)  # tidak menghapus favorit Budi
    assert favorite_rows(db_session) == 1


def test_cannot_favorite_unpublished_or_missing(client, db_session):
    dests = seed_destinations(db_session)
    headers = auth_headers(client)
    draft = next(d for d in dests if d.status == DataStatus.DRAFT)
    assert client.put(f"{URL}/{draft.id}", headers=headers).status_code == 404
    r = client.put(f"{URL}/{uuid.uuid4()}", headers=headers)
    assert r.status_code == 404 and error_of(r)["message"] == "Destinasi tidak ditemukan"
    assert client.put(f"{URL}/bukan-uuid", headers=headers).status_code == 422
    assert favorite_rows(db_session) == 0


def test_only_sdd_methods_exist(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = auth_headers(client)
    assert client.get(f"{URL}/{dest.id}", headers=headers).status_code == 405
    assert client.get(URL, headers=headers).status_code == 404
