"""Verifikasi pengajuan usaha oleh Pengelola / Admin (SDD 8.2: GET /businesses, PATCH /businesses/:id/review)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from app.models.business import Business, BusinessStatus
from app.models.destination import Destination
from app.models.user import UserRole
from tests.helpers import API, auth_headers, error_of, seed_destinations

URL = f"{API}/businesses"


def submit(client, email, name="Warung Sate Pak Made", created_offset=0, db=None):
    headers = auth_headers(client, email)
    response = client.post(URL, json={"name": name, "category_id": 1, "contact": "0812-3456-7890"}, headers=headers)
    assert response.status_code == 201, response.text
    business_id = response.json()["id"]
    if db is not None and created_offset:
        when = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=created_offset)
        db.execute(update(Business).where(Business.id == uuid.UUID(business_id)).values(created_at=when))
        db.commit()
    return business_id, headers


@pytest.fixture()
def reviewer(client, db_session):
    seed_destinations(db_session)  # sekaligus membuat kategori
    return auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db_session)


def review(client, headers, business_id, **body):
    return client.patch(f"{URL}/{business_id}/review", json=body, headers=headers)


def test_only_pengelola_and_admin(client, db_session, reviewer):
    business_id, owner = submit(client, "budi@example.com")
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers=owner).status_code == 403
    assert client.get(f"{URL}/{business_id}", headers=owner).status_code == 403
    assert review(client, owner, business_id, status="APPROVED").status_code == 403
    admin = auth_headers(client, "admin@example.com", role=UserRole.ADMIN, db=db_session)
    assert client.get(URL, headers=admin).status_code == 200
    # /businesses/me tetap milik User
    assert client.get(f"{URL}/me", headers=owner).status_code == 200


def test_list_with_status_filter_and_queue_order(client, db_session, reviewer):
    old, _ = submit(client, "a@example.com", "Usaha Lama", created_offset=1, db=db_session)
    new, _ = submit(client, "b@example.com", "Usaha Baru", created_offset=2, db=db_session)
    done, _ = submit(client, "c@example.com", "Usaha Ditolak", created_offset=3, db=db_session)
    review(client, reviewer, done, status="REJECTED", reject_reason="Kontak tidak aktif")

    pending = client.get(URL, params={"status": "PENDING"}, headers=reviewer).json()
    assert [b["id"] for b in pending["data"]] == [old, new]  # terlama dulu
    assert pending["meta"]["total"] == 2
    first = pending["data"][0]
    assert first["owner"]["email"] == "a@example.com" and first["reviewer"] is None

    everything = client.get(URL, headers=reviewer).json()
    assert [b["id"] for b in everything["data"]] == [done, new, old]  # terbaru dulu
    assert client.get(URL, params={"status": "LAINNYA"}, headers=reviewer).status_code == 422


def test_approve(client, db_session, reviewer):
    business_id, owner = submit(client, "budi@example.com")
    response = review(client, reviewer, business_id, status="APPROVED")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "APPROVED" and body["reject_reason"] is None
    assert body["reviewer"]["name"] == "Tester" and body["reviewed_at"] is not None
    assert body["destination_id"] is None

    mine = client.get(f"{URL}/me", headers=owner).json()
    assert mine["status"] == "APPROVED"

    # Keputusan final
    again = review(client, reviewer, business_id, status="REJECTED", reject_reason="Berubah pikiran")
    assert again.status_code == 409
    assert "sudah diputuskan (APPROVED)" in error_of(again)["message"]


def test_reject_needs_reason_and_owner_can_apply_again(client, db_session, reviewer):
    business_id, owner = submit(client, "budi@example.com")
    for body in ({"status": "REJECTED"}, {"status": "REJECTED", "reject_reason": "  no "}):
        assert review(client, reviewer, business_id, **body).status_code == 422

    response = review(client, reviewer, business_id, status="REJECTED", reject_reason="Alamat belum diisi")
    assert response.json()["status"] == "REJECTED"
    assert response.json()["reject_reason"] == "Alamat belum diisi"

    response = client.post(URL, json={"name": "Usaha Kedua", "category_id": 1}, headers=owner)
    assert response.status_code == 201  # REJECTED tidak menghalangi pengajuan baru


@pytest.mark.parametrize(
    "body",
    [
        {"status": "APPROVED", "reject_reason": "Tidak perlu alasan"},
        {"status": "REJECTED", "reject_reason": "Ditolak saja", "destination_id": str(uuid.uuid4())},
        {"status": "PENDING"},
        {"status": "APPROVED", "reviewed_by": str(uuid.uuid4())},
    ],
)
def test_invalid_review_body(client, reviewer, body):
    business_id, _ = submit(client, "budi@example.com")
    assert review(client, reviewer, business_id, **body).status_code == 422


def test_approve_with_destination_link(client, db_session, reviewer):
    destination_id = db_session.scalar(select(Destination.id).where(Destination.slug == "wisata-00"))
    first, _ = submit(client, "a@example.com")
    second, _ = submit(client, "b@example.com")

    missing = review(client, reviewer, first, status="APPROVED", destination_id=str(uuid.uuid4()))
    assert missing.status_code == 422
    assert error_of(missing)["details"] == {"destination_id": "Destinasi tidak ditemukan"}

    response = review(client, reviewer, first, status="APPROVED", destination_id=str(destination_id))
    assert response.json()["destination_id"] == str(destination_id)

    taken = review(client, reviewer, second, status="APPROVED", destination_id=str(destination_id))
    assert taken.status_code == 422
    assert error_of(taken)["details"] == {"destination_id": "Destinasi ini sudah ditautkan ke usaha lain"}
    db_session.expire_all()
    assert db_session.get(Business, uuid.UUID(second)).status == BusinessStatus.PENDING


def test_unknown_business_is_404(client, reviewer):
    assert client.get(f"{URL}/{uuid.uuid4()}", headers=reviewer).status_code == 404
    assert review(client, reviewer, uuid.uuid4(), status="APPROVED").status_code == 404


def test_dashboard_counts_pending(client, db_session, reviewer):
    business_id, _ = submit(client, "budi@example.com")
    assert client.get(f"{API}/dashboard/stats", headers=reviewer).json()["businesses_pending"] == 1
    review(client, reviewer, business_id, status="APPROVED")
    assert client.get(f"{API}/dashboard/stats", headers=reviewer).json()["businesses_pending"] == 0
