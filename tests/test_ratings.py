import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select, update

from app.core.config import settings
from app.models.home import DataStatus, Destination
from app.models.rating import Rating
from tests.test_auth import login, register
from tests.test_home import seed

MY = "/api/v1/users/me/ratings"
HOME = "/api/v1/home"


def headers_for(client, email="tester@example.com"):
    register(client, email=email)
    token = login(client, email=email).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def fresh_destination(db, dests):
    """Destinasi PUBLISHED dengan avg_rating/rating_count dari seed di-nol-kan."""
    target = dests[0]
    db.execute(
        update(Destination)
        .where(Destination.id == target.id)
        .values(avg_rating=Decimal(0), rating_count=0)
    )
    db.commit()
    return target


def destination_summary(db, destination_id):
    db.expire_all()
    d = db.get(Destination, destination_id)
    return float(d.avg_rating), d.rating_count


def rating_rows(db):
    return db.scalar(select(func.count()).select_from(Rating))


def test_my_rating_endpoints_require_login(client, db_session):
    dests = seed(db_session)
    target = f"{MY}/{dests[0].id}"
    assert client.get(target).status_code == 401
    assert client.put(target, json={"score": 5}).status_code == 401
    assert client.delete(target).status_code == 401


def test_rate_update_and_delete_recomputes_summary(client, db_session):
    dests = seed(db_session)
    dest = fresh_destination(db_session, dests)
    target = f"{MY}/{dest.id}"
    h1 = headers_for(client, "a@example.com")
    h2 = headers_for(client, "b@example.com")

    body = client.get(target, headers=h1).json()
    assert body["my_rating"] is None
    assert body["avg_rating"] == 0 and body["rating_count"] == 0

    r = client.put(target, json={"score": 5, "comment": "  Bagus   sekali  "}, headers=h1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["my_rating"]["score"] == 5
    assert body["my_rating"]["comment"] == "Bagus sekali"
    assert body["avg_rating"] == 5 and body["rating_count"] == 1
    first_created_at = body["my_rating"]["created_at"]

    r = client.put(target, json={"score": 2}, headers=h2)
    assert r.json()["avg_rating"] == 3.5 and r.json()["rating_count"] == 2

    # Ubah rating: tetap 1 baris per user, created_at tidak berubah, comment bisa dikosongkan.
    r = client.put(target, json={"score": 4, "comment": "   "}, headers=h1)
    body = r.json()
    assert body["my_rating"] == {"score": 4, "comment": None, "created_at": first_created_at}
    assert body["avg_rating"] == 3 and body["rating_count"] == 2
    assert rating_rows(db_session) == 2
    assert destination_summary(db_session, dest.id) == (3.0, 2)

    # Detail destinasi ikut berubah (tidak di-cache).
    detail = client.get(f"{HOME}/destinations/{dest.id}").json()
    assert detail["avg_rating"] == 3 and detail["rating_count"] == 2

    for _ in range(2):  # DELETE kedua tetap sukses
        r = client.delete(target, headers=h1)
        assert r.status_code == 200
        assert r.json()["my_rating"] is None
        assert r.json()["avg_rating"] == 2 and r.json()["rating_count"] == 1

    client.delete(target, headers=h2)
    assert destination_summary(db_session, dest.id) == (0.0, 0)
    assert rating_rows(db_session) == 0


def test_average_is_rounded_to_two_decimals(client, db_session):
    dests = seed(db_session)
    dest = fresh_destination(db_session, dests)
    for i, score in enumerate([5, 4, 4]):
        client.put(f"{MY}/{dest.id}", json={"score": score}, headers=headers_for(client, f"u{i}@example.com"))
    assert destination_summary(db_session, dest.id) == (4.33, 3)


def test_rating_does_not_touch_destination_updated_at(client, db_session):
    dests = seed(db_session)
    dest = dests[0]
    db_session.refresh(dest)
    before = dest.updated_at
    client.put(f"{MY}/{dest.id}", json={"score": 3}, headers=headers_for(client))
    db_session.expire_all()
    assert db_session.get(Destination, dest.id).updated_at == before


def test_rating_validation_and_unpublished(client, db_session):
    dests = seed(db_session)
    headers = headers_for(client)
    target = f"{MY}/{dests[0].id}"
    for bad in ({"score": 0}, {"score": 6}, {}, {"score": "lima"},
                {"score": 3, "comment": "x" * (settings.RATING_COMMENT_MAX_LENGTH + 1)}):
        assert client.put(target, json=bad, headers=headers).status_code == 422, bad

    draft = next(d for d in dests if d.status == DataStatus.DRAFT)
    assert client.put(f"{MY}/{draft.id}", json={"score": 5}, headers=headers).status_code == 404
    assert client.get(f"{MY}/{draft.id}", headers=headers).status_code == 404
    assert client.put(f"{MY}/{uuid.uuid4()}", json={"score": 5}, headers=headers).status_code == 404
    assert client.put(f"{MY}/bukan-uuid", json={"score": 5}, headers=headers).status_code == 422
    assert rating_rows(db_session) == 0


def test_can_delete_rating_after_destination_unpublished(client, db_session):
    dests = seed(db_session)
    dest = fresh_destination(db_session, dests)
    headers = headers_for(client)
    client.put(f"{MY}/{dest.id}", json={"score": 5}, headers=headers)
    db_session.execute(
        update(Destination).where(Destination.id == dest.id).values(status=DataStatus.DRAFT)
    )
    db_session.commit()

    r = client.delete(f"{MY}/{dest.id}", headers=headers)
    assert r.status_code == 200
    assert rating_rows(db_session) == 0
    assert client.delete(f"{MY}/{uuid.uuid4()}", headers=headers).status_code == 404


def test_comment_keeps_line_breaks():
    from app.schemas.rating import RatingIn

    payload = RatingIn(score=4, comment="  Baris satu  \n\n\n\n  baris   dua ")
    assert payload.comment == "Baris satu\n\nbaris dua"


# ---------------- Daftar ulasan publik ----------------


def seed_reviews(db, destination_id, n):
    """n ulasan dari n user berbeda, created_at berurutan (sebagian kembar)."""
    from app.models.user import User

    base = datetime(2026, 3, 1)
    for i in range(n):
        user = User(name=f"Pengulas {i:02d}", email=f"r{i}@example.com", password_hash="x")
        db.add(user)
        db.flush()
        db.add(
            Rating(
                user_id=user.id,
                destination_id=destination_id,
                score=1 + i % 5,
                comment=f"Ulasan {i:02d}",
                # kembar per 2 -> menguji pemutus seri (id) pada cursor
                created_at=base + timedelta(hours=i // 2),
            )
        )
    db.commit()


def test_reviews_newest_first_with_cursor(client, db_session):
    dests = seed(db_session)
    dest = dests[0]
    seed_reviews(db_session, dest.id, 13)
    headers = headers_for(client)
    url = f"{HOME}/destinations/{dest.id}/ratings"

    seen, cursor, pages = [], None, 0
    while True:
        params = {"limit": 5, **({"cursor": cursor} if cursor else {})}
        r = client.get(url, params=params, headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        pages += 1
        assert body["total"] == (13 if pages == 1 else None)
        assert body["locked"] is False
        seen += body["items"]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert pages == 3
    assert len(seen) == 13 and len({item["id"] for item in seen}) == 13
    times = [item["created_at"] for item in seen]
    assert times == sorted(times, reverse=True)
    assert seen[0]["user_name"].startswith("Pengulas")
    assert set(seen[0]) == {"id", "user_name", "score", "comment", "created_at"}  # tanpa email

    assert client.get(url, params={"cursor": "rusak"}, headers=headers).status_code == 400
    # cursor daftar lain (favorit) ditolak
    from app.services.home_service import encode_cursor

    other = encode_cursor("favorites", [datetime(2026, 1, 1), uuid.uuid4()])
    assert client.get(url, params={"cursor": other}, headers=headers).status_code == 400


def test_guest_sees_first_page_only(client, db_session):
    dests = seed(db_session)
    seed_reviews(db_session, dests[0].id, settings.REVIEW_PAGE_SIZE + 3)
    url = f"{HOME}/destinations/{dests[0].id}/ratings"

    body = client.get(url, params={"limit": 50}).json()
    assert len(body["items"]) == settings.REVIEW_PAGE_SIZE
    assert body["locked"] is True and body["has_more"] is False and body["next_cursor"] is None
    assert body["total"] == settings.REVIEW_PAGE_SIZE + 3
    assert client.get(url, params={"cursor": "abc"}).status_code == 401

    empty = client.get(f"{HOME}/destinations/{dests[1].id}/ratings").json()
    assert empty == {
        "items": [], "total": 0, "limit": settings.REVIEW_PAGE_SIZE,
        "has_more": False, "next_cursor": None, "locked": False,
    }


def test_reviews_of_unpublished_destination_404(client, db_session):
    dests = seed(db_session)
    draft = next(d for d in dests if d.status == DataStatus.DRAFT)
    assert client.get(f"{HOME}/destinations/{draft.id}/ratings").status_code == 404
    assert client.get(f"{HOME}/destinations/{uuid.uuid4()}/ratings").status_code == 404


def test_rating_rate_limited(client, db_session, monkeypatch):
    dests = seed(db_session)
    headers = headers_for(client)
    monkeypatch.setattr(settings, "RATING_RATE_LIMIT", 3)
    target = f"{MY}/{dests[0].id}"
    codes = [client.put(target, json={"score": 4}, headers=headers).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
