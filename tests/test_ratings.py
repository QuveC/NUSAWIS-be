"""POST /destinations/:id/ratings dan fuzzy quality_score (SDD 7.4)."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update

from app.core.config import settings
from app.models.destination import DataStatus, Destination
from app.models.rating import Rating
from app.models.user import User, UserRole
from app.services.fuzzy_rating import quality_score, trapezoid
from app.services.rating_service import public_name, recompute_all_quality_scores
from tests.helpers import API, auth_headers, error_of, seed_destinations


def url(destination_id) -> str:
    return f"{API}/destinations/{destination_id}/ratings"


def fresh_destination(db):
    """Destinasi PUBLISHED dengan ringkasan rating dikosongkan."""
    target = seed_destinations(db)[0]
    db.execute(update(Destination).where(Destination.id == target.id).values(avg_rating=0, rating_count=0))
    db.commit()
    return target


def rating_rows(db) -> int:
    return db.scalar(select(func.count()).select_from(Rating))


# ---------------- Fuzzy (fungsi murni) ----------------


def test_trapezoid_membership():
    assert trapezoid(2, 1, 1, 2, 3) == 1  # di puncak
    assert trapezoid(2.5, 1, 1, 2, 3) == 0.5  # sisi turun
    assert trapezoid(3.5, 3, 4, 5, 5) == 0.5  # sisi naik
    assert trapezoid(3, 1, 1, 2, 3) == 0  # di luar
    assert trapezoid(1000, 15, 30, float("inf"), float("inf")) == 1  # bahu kanan tak hingga


@pytest.mark.parametrize(
    "avg, count, expected",
    [
        (None, 0, 50),  # tanpa rating: R = 3 (netral), N sedikit -> 50
        (1, 1, 35),  # rendah & sedikit
        (4, 8, 80),  # tinggi & cukup
        (5, 40, 90),  # tinggi & banyak
        (2, 40, 20),  # rendah & banyak
        (3.5, 5, 61.94),  # campuran 4 aturan: (25 + 22 + 32.5 + 32) / 1.8
    ],
)
def test_quality_score_matches_sdd_rule_table(avg, count, expected):
    assert quality_score(avg, count) == expected


# ---------------- Endpoint ----------------


def test_rating_requires_login_and_user_role(client, db_session):
    dest = seed_destinations(db_session)[0]
    assert client.post(url(dest.id), json={"score": 5}).status_code == 401

    for i, role in enumerate([UserRole.PENGELOLA, UserRole.ADMIN]):  # SDD 9.1
        headers = auth_headers(client, f"staf{i}@example.com", role=role, db=db_session)
        r = client.post(url(dest.id), json={"score": 5}, headers=headers)
        assert r.status_code == 403 and error_of(r)["code"] == "FORBIDDEN"


def test_create_then_update_rating(client, db_session):
    dest = fresh_destination(db_session)
    budi = auth_headers(client, "budi@example.com")
    sari = auth_headers(client, "sari@example.com")

    r = client.post(url(dest.id), json={"score": 5, "comment": "  Bagus   sekali  "}, headers=budi)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["rating"]["score"] == 5 and body["rating"]["comment"] == "Bagus sekali"
    assert body["destination"] == {
        "id": str(dest.id), "avg_rating": 5.0, "rating_count": 1, "quality_score": 65.0
    }
    first_created_at = body["rating"]["created_at"]

    r = client.post(url(dest.id), json={"score": 2}, headers=sari)
    assert r.status_code == 201
    assert r.json()["destination"]["avg_rating"] == 3.5

    # Kirim lagi = ubah rating lama (200), tetap 1 baris per user.
    r = client.post(url(dest.id), json={"score": 4}, headers=budi)
    assert r.status_code == 200
    body = r.json()
    assert body["rating"] == {"score": 4, "comment": None, "created_at": first_created_at}
    assert body["destination"]["avg_rating"] == 3.0 and body["destination"]["rating_count"] == 2
    assert body["destination"]["quality_score"] == quality_score(3.0, 2)
    assert rating_rows(db_session) == 2

    # Detail wisata ikut berubah.
    detail = client.get(f"{API}/destinations/{dest.slug}").json()
    assert detail["avg_rating"] == 3.0 and detail["rating_count"] == 2
    assert detail["quality_score"] == quality_score(3.0, 2)


def test_average_rounded_to_two_decimals(client, db_session):
    dest = fresh_destination(db_session)
    for i, score in enumerate([5, 4, 4]):
        client.post(url(dest.id), json={"score": score}, headers=auth_headers(client, f"u{i}@example.com"))
    db_session.expire_all()
    saved = db_session.get(Destination, dest.id)
    assert saved.avg_rating == Decimal("4.33") and saved.rating_count == 3


def test_rating_does_not_change_destination_updated_at(client, db_session):
    dest = seed_destinations(db_session)[0]
    before = db_session.get(Destination, dest.id).updated_at
    client.post(url(dest.id), json={"score": 3}, headers=auth_headers(client))
    db_session.expire_all()
    assert db_session.get(Destination, dest.id).updated_at == before


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"score": 0}, "score"),
        ({"score": 6}, "score"),
        ({"score": "lima"}, "score"),
        ({}, "score"),
        ({"score": 3, "comment": "x" * (settings.RATING_COMMENT_MAX_LENGTH + 1)}, "comment"),
    ],
)
def test_rating_validation(client, db_session, payload, field):
    dest = seed_destinations(db_session)[0]
    r = client.post(url(dest.id), json=payload, headers=auth_headers(client))
    assert r.status_code == 422
    error = error_of(r)
    assert error["code"] == "VALIDATION_FAILED" and field in error["details"]
    assert rating_rows(db_session) == 0


def test_cannot_rate_unpublished_or_missing_destination(client, db_session):
    dests = seed_destinations(db_session)
    headers = auth_headers(client)
    draft = next(d for d in dests if d.status == DataStatus.DRAFT)
    assert client.post(url(draft.id), json={"score": 5}, headers=headers).status_code == 404
    assert client.post(url(uuid.uuid4()), json={"score": 5}, headers=headers).status_code == 404
    r = client.post(url("bukan-uuid"), json={"score": 5}, headers=headers)
    assert r.status_code == 422 and "destination_id" in error_of(r)["details"]
    assert rating_rows(db_session) == 0


# ---------------- Hitung ulang semua (perawatan, sql/005) ----------------


def test_recompute_all_quality_scores(db_session):
    target = fresh_destination(db_session)
    users = [User(name=f"U{i}", email=f"u{i}@x.test", password_hash="x", role=UserRole.USER) for i in range(2)]
    db_session.add_all(users)
    db_session.flush()
    # Rating dimasukkan langsung (seperti dummy_data.sql): ringkasan destinasi belum ikut berubah.
    db_session.add_all(
        [Rating(user_id=users[0].id, destination_id=target.id, score=4),
         Rating(user_id=users[1].id, destination_id=target.id, score=5)]
    )  # fmt: skip
    db_session.commit()

    updated = recompute_all_quality_scores(db_session)

    assert updated == db_session.scalar(select(func.count()).select_from(Destination))
    db_session.refresh(target)
    assert target.avg_rating == Decimal("4.50")
    assert target.rating_count == 2
    assert float(target.quality_score) == quality_score(4.5, 2)


# ---------------- Daftar ulasan publik ----------------


def add_reviews(db, destination, count: int) -> None:
    """`count` ulasan dari user berbeda; ulasan ke-0 paling lama."""
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for i in range(count):
        user = User(name=f"Pengulas Nomor{i}", email=f"pengulas{i}@example.com", password_hash="x")
        db.add(user)
        db.flush()
        db.add(
            Rating(
                user_id=user.id,
                destination_id=destination.id,
                score=i % 5 + 1,
                comment=f"Ulasan {i}",
                created_at=start + timedelta(hours=i),
            )
        )
    db.commit()


@pytest.mark.parametrize(
    "name, expected",
    [("Budi", "Budi"), ("Budi Santoso", "Budi S."), ("Budi Agus santoso", "Budi S.")],
)
def test_public_name_hides_last_name(name, expected):
    assert public_name(name) == expected


def test_reviews_are_public_newest_first_and_paginated(client, db_session):
    dest = fresh_destination(db_session)
    add_reviews(db_session, dest, 5)

    first = client.get(url(dest.slug), params={"per_page": 2})
    assert first.status_code == 200, first.text
    assert first.json()["meta"] == {"page": 1, "per_page": 2, "total": 5}
    pages = [client.get(url(dest.slug), params={"per_page": 2, "page": n}).json()["data"] for n in (1, 2, 3, 4)]
    assert [[r["comment"] for r in p] for p in pages] == [
        ["Ulasan 4", "Ulasan 3"],
        ["Ulasan 2", "Ulasan 1"],
        ["Ulasan 0"],
        [],
    ]


def test_reviews_do_not_leak_personal_data(client, db_session):
    dest = fresh_destination(db_session)
    add_reviews(db_session, dest, 1)
    user = db_session.scalar(select(User).where(User.email == "pengulas0@example.com"))

    r = client.get(url(dest.slug))
    [review] = r.json()["data"]
    assert set(review) == {"id", "user_name", "score", "comment", "created_at", "is_mine"}
    assert review["user_name"] == "Pengulas N."
    for secret in (user.email, user.name, str(user.id)):
        assert secret not in r.text


def test_reviews_mark_only_my_own(client, db_session):
    dest = fresh_destination(db_session)
    add_reviews(db_session, dest, 1)
    budi = auth_headers(client, "budi@example.com")
    client.post(url(dest.id), json={"score": 4, "comment": "Punya saya"}, headers=budi)

    mine = {r["comment"]: r["is_mine"] for r in client.get(url(dest.slug), headers=budi).json()["data"]}
    assert mine == {"Punya saya": True, "Ulasan 0": False}
    guest = client.get(url(dest.slug)).json()["data"]
    assert [r["is_mine"] for r in guest] == [False, False]


def test_reviews_empty_missing_and_unpublished(client, db_session):
    dest = fresh_destination(db_session)
    assert client.get(url(dest.slug)).json() == {"data": [], "meta": {"page": 1, "per_page": settings.PAGE_SIZE, "total": 0}}

    db_session.execute(update(Destination).where(Destination.id == dest.id).values(status=DataStatus.DRAFT))
    db_session.commit()
    for slug in (dest.slug, "tidak-ada"):
        r = client.get(url(slug))
        assert r.status_code == 404 and error_of(r)["code"] == "NOT_FOUND"


@pytest.mark.parametrize("params", [{"page": 0}, {"per_page": 0}, {"per_page": settings.MAX_PAGE_SIZE + 1}])
def test_reviews_reject_invalid_pagination(client, db_session, params):
    dest = fresh_destination(db_session)
    assert client.get(url(dest.slug), params=params).status_code == 422
