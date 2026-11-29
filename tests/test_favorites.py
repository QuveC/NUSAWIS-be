import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select, update

from app.core.config import settings
from app.models.favorite import Favorite
from app.models.home import DataStatus, Destination
from tests.test_auth import login, register
from tests.test_home import PHOTO_A, seed

API = "/api/v1/users/me/favorites"


def headers_for(client, email="tester@example.com"):
    register(client, email=email)
    token = login(client, email=email).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def favorite_rows(db):
    return db.scalar(select(func.count()).select_from(Favorite))


def test_favorites_require_login(client, db_session):
    dests = seed(db_session)
    target = f"{API}/{dests[0].id}"
    assert client.get(API).status_code == 401
    assert client.get(target).status_code == 401
    assert client.put(target).status_code == 401
    assert client.delete(target).status_code == 401


def test_add_check_list_remove_idempotent(client, db_session):
    dests = seed(db_session)
    headers = headers_for(client)
    target = f"{API}/{dests[0].id}"

    assert client.get(target, headers=headers).json()["is_favorite"] is False

    for _ in range(2):  # PUT kedua tidak membuat duplikat / error
        r = client.put(target, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json() == {"destination_id": str(dests[0].id), "is_favorite": True}
    assert favorite_rows(db_session) == 1
    assert client.get(target, headers=headers).json()["is_favorite"] is True

    body = client.get(API, headers=headers).json()
    assert body["total"] == 1 and body["has_more"] is False and body["next_cursor"] is None
    item = body["items"][0]
    assert item["slug"] == dests[0].slug
    assert item["cover_photo_url"] == PHOTO_A
    assert item["favorited_at"]
    assert item["crowd"] == {"level": None, "updated_at": None}
    assert "description" not in item  # versi kartu, bukan detail

    for _ in range(2):  # DELETE kedua tetap sukses
        r = client.delete(target, headers=headers)
        assert r.status_code == 200
        assert r.json()["is_favorite"] is False
    assert favorite_rows(db_session) == 0
    assert client.get(target, headers=headers).json()["is_favorite"] is False
    assert client.get(API, headers=headers).json()["items"] == []


def test_cannot_favorite_draft_or_missing_destination(client, db_session):
    dests = seed(db_session)
    headers = headers_for(client)
    draft = next(d for d in dests if d.status == DataStatus.DRAFT)

    assert client.put(f"{API}/{draft.id}", headers=headers).status_code == 404
    assert client.put(f"{API}/{uuid.uuid4()}", headers=headers).status_code == 404
    assert client.put(f"{API}/bukan-uuid", headers=headers).status_code == 422
    assert favorite_rows(db_session) == 0


def test_list_newest_first_with_cursor_pagination(client, db_session):
    dests = seed(db_session)[:7]
    headers = headers_for(client)
    for d in dests:
        assert client.put(f"{API}/{d.id}", headers=headers).status_code == 200

    # Waktu diatur manual supaya urutan pasti; dua baris sengaja kembar
    # untuk menguji pemutus seri (destination_id) pada cursor.
    base = datetime(2026, 11, 1, 8, 0, 0, 123456)
    offsets = [0, 5, 3, 3, 1, 6, 2]
    for d, minutes in zip(dests, offsets):
        db_session.execute(
            update(Favorite)
            .where(Favorite.destination_id == d.id)
            .values(created_at=base + timedelta(minutes=minutes))
        )
    db_session.commit()
    expected = [
        d.slug
        for d, _ in sorted(
            zip(dests, offsets), key=lambda pair: (pair[1], pair[0].id), reverse=True
        )
    ]

    slugs, totals, cursor = [], [], None
    for _ in range(10):
        params = {"limit": 3, **({"cursor": cursor} if cursor else {})}
        r = client.get(API, params=params, headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        slugs += [item["slug"] for item in body["items"]]
        totals.append(body["total"])
        cursor = body["next_cursor"]
        assert body["has_more"] is bool(cursor)
        if not cursor:
            break

    assert slugs == expected
    assert totals == [7, None, None]  # total hanya di halaman pertama


def test_invalid_or_foreign_cursor_rejected(client, db_session):
    seed(db_session)
    headers = headers_for(client)
    assert client.get(API, params={"cursor": "bukan-cursor"}, headers=headers).status_code == 400

    home = client.get("/api/v1/home/destinations", params={"limit": 2}, headers=headers).json()
    r = client.get(API, params={"cursor": home["next_cursor"]}, headers=headers)
    assert r.status_code == 400


def test_unpublished_destination_hidden_but_still_removable(client, db_session):
    dests = seed(db_session)
    headers = headers_for(client)
    for d in dests[:2]:
        client.put(f"{API}/{d.id}", headers=headers)

    db_session.execute(
        update(Destination).where(Destination.id == dests[1].id).values(status=DataStatus.DRAFT)
    )
    db_session.commit()

    body = client.get(API, headers=headers).json()
    assert [item["slug"] for item in body["items"]] == [dests[0].slug]
    assert body["total"] == 1

    assert client.delete(f"{API}/{dests[1].id}", headers=headers).status_code == 200
    assert favorite_rows(db_session) == 1


def test_favorites_are_per_user(client, db_session):
    dests = seed(db_session)
    alice = headers_for(client, "alice@example.com")
    bob = headers_for(client, "bob@example.com")

    client.put(f"{API}/{dests[0].id}", headers=alice)
    assert client.get(API, headers=bob).json()["total"] == 0
    assert client.get(f"{API}/{dests[0].id}", headers=bob).json()["is_favorite"] is False

    client.delete(f"{API}/{dests[0].id}", headers=bob)  # tidak menyentuh milik alice
    assert client.get(API, headers=alice).json()["total"] == 1


def test_favorites_rate_limited_per_user(client, db_session, monkeypatch):
    dests = seed(db_session)
    headers = headers_for(client)
    monkeypatch.setattr(settings, "FAVORITE_RATE_LIMIT", 2)

    assert client.put(f"{API}/{dests[0].id}", headers=headers).status_code == 200
    assert client.get(API, headers=headers).status_code == 200
    r = client.get(API, headers=headers)
    assert r.status_code == 429
    assert "retry-after" in r.headers
