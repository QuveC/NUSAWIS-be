"""Dashboard Usaha (Pelaku Usaha): profil, produk/jasa, foto."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.models.business import Business, BusinessStatus
from app.models.destination import Destination
from app.models.system import AuditLog
from tests.helpers import API, auth_headers, error_of, seed_destinations

URL = f"{API}/businesses"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def media_path(url: str) -> Path:
    return Path(settings.MEDIA_ROOT) / url.removeprefix(settings.MEDIA_BASE_URL + "/")


def make_owner(client, db, email="budi@example.com", status=BusinessStatus.APPROVED):
    headers = auth_headers(client, email)
    response = client.post(URL, json={"name": "Warung Sate Budi", "category_id": 1}, headers=headers)
    business_id = uuid.UUID(response.json()["id"])
    if status != BusinessStatus.PENDING:
        db.execute(update(Business).where(Business.id == business_id).values(status=status, reject_reason="x"))
        db.commit()
    return headers, business_id


@pytest.fixture()
def owner(client, db_session):
    seed_destinations(db_session)
    return make_owner(client, db_session)


def test_only_approved_business_owner(client, db_session):
    seed_destinations(db_session)
    pending, _ = make_owner(client, db_session, "a@example.com", BusinessStatus.PENDING)
    rejected, _ = make_owner(client, db_session, "b@example.com", BusinessStatus.REJECTED)
    nobody = auth_headers(client, "c@example.com")
    for headers in (pending, rejected, nobody):
        response = client.get(f"{URL}/me/dashboard", headers=headers)
        assert response.status_code == 403
        assert client.get(f"{URL}/me/products", headers=headers).status_code == 403
    assert client.get(f"{URL}/me/dashboard").status_code == 401


def test_dashboard_and_linked_destination(client, db_session, owner):
    headers, business_id = owner
    body = client.get(f"{URL}/me/dashboard", headers=headers).json()
    assert body["business"]["status"] == "APPROVED"
    assert (body["product_count"], body["photo_count"], body["destination"]) == (0, 0, None)

    dest = db_session.scalar(select(Destination).where(Destination.slug == "wisata-02"))
    db_session.execute(update(Business).where(Business.id == business_id).values(destination_id=dest.id))
    db_session.commit()
    client.get(f"{API}/destinations/wisata-02")  # 2 kunjungan anonim
    client.get(f"{API}/destinations/wisata-02")
    linked = client.get(f"{URL}/me/dashboard", headers=headers).json()["destination"]
    assert linked["slug"] == "wisata-02" and linked["views_30d"] == 2


def test_update_profile_is_audited(client, db_session, owner):
    headers, business_id = owner
    response = client.patch(
        f"{URL}/me", json={"name": "Sate Budi Asli", "contact": "0812-1111-2222", "category_id": 2}, headers=headers
    )
    assert response.status_code == 200
    assert (response.json()["name"], response.json()["category"]["id"]) == ("Sate Budi Asli", 2)
    assert response.json()["status"] == "APPROVED"  # tidak kembali ke verifikasi
    log = db_session.scalar(select(AuditLog).where(AuditLog.entity_type == "business"))
    assert log.diff["name"] == {"old": "Warung Sate Budi", "new": "Sate Budi Asli"}

    for body in ({"category_id": 99}, {"name": None}, {"contact": "abc"}, {"status": "APPROVED"}):
        assert client.patch(f"{URL}/me", json=body, headers=headers).status_code == 422


def test_products_crud(client, db_session, owner):
    headers, _ = owner
    first = client.post(f"{URL}/me/products", json={"name": "Sate Ayam", "price": 25_000, "sort_order": 2}, headers=headers)
    assert first.status_code == 201
    second = client.post(f"{URL}/me/products", json={"name": "Es Teh", "description": " Manis  \n\n\n dingin "}, headers=headers)
    assert second.json()["description"] == "Manis\n\ndingin" and second.json()["price"] is None

    assert [p["name"] for p in client.get(f"{URL}/me/products", headers=headers).json()] == ["Es Teh", "Sate Ayam"]

    pid = first.json()["id"]
    updated = client.patch(f"{URL}/me/products/{pid}", json={"price": 30_000}, headers=headers).json()
    assert updated["price"] == 30_000 and updated["name"] == "Sate Ayam"
    for body in ({"price": -1}, {"name": "x"}, {"name": None}, {"business_id": str(uuid.uuid4())}):
        assert client.patch(f"{URL}/me/products/{pid}", json=body, headers=headers).status_code == 422

    # Produk usaha lain -> 404
    other, _ = make_owner(client, db_session, "lain@example.com")
    assert client.patch(f"{URL}/me/products/{pid}", json={"price": 1}, headers=other).status_code == 404
    assert client.delete(f"{URL}/me/products/{pid}", headers=other).status_code == 404

    assert client.delete(f"{URL}/me/products/{pid}", headers=headers).status_code == 204
    assert len(client.get(f"{URL}/me/products", headers=headers).json()) == 1


def test_product_limit(client, db_session, owner, monkeypatch):
    monkeypatch.setattr(settings, "BUSINESS_MAX_PRODUCTS", 1)
    headers, _ = owner
    client.post(f"{URL}/me/products", json={"name": "Satu"}, headers=headers)
    assert client.post(f"{URL}/me/products", json={"name": "Dua"}, headers=headers).status_code == 409


def test_product_photo_replaces_file(client, db_session, owner):
    headers, _ = owner
    pid = client.post(f"{URL}/me/products", json={"name": "Sate Ayam"}, headers=headers).json()["id"]
    first = client.post(f"{URL}/me/products/{pid}/photo", files={"file": ("a.png", PNG, "image/png")}, headers=headers)
    assert first.status_code == 200
    old_url = first.json()["photo_url"]
    assert old_url.endswith(".png") and media_path(old_url).read_bytes() == PNG

    second = client.post(f"{URL}/me/products/{pid}/photo", files={"file": ("b.jpg", JPG, "image/jpeg")}, headers=headers)
    new_url = second.json()["photo_url"]
    assert new_url.endswith(".jpg") and media_path(new_url).exists()
    assert not media_path(old_url).exists()  # file lama dihapus

    client.delete(f"{URL}/me/products/{pid}", headers=headers)
    assert not media_path(new_url).exists()


def test_business_photos(client, db_session, owner, monkeypatch):
    headers, _ = owner
    response = client.post(
        f"{URL}/me/photos",
        files={"file": ("depan.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 32, "image/webp")},
        data={"caption": "  Tampak   depan ", "sort_order": "1"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    photo = response.json()
    assert photo["caption"] == "Tampak depan" and photo["url"].endswith(".webp")
    assert len(client.get(f"{URL}/me/photos", headers=headers).json()) == 1

    monkeypatch.setattr(settings, "BUSINESS_MAX_PHOTOS", 1)
    full = client.post(f"{URL}/me/photos", files={"file": ("x.png", PNG, "image/png")}, headers=headers)
    assert full.status_code == 409

    assert client.delete(f"{URL}/me/photos/{photo['id']}", headers=headers).status_code == 204
    assert not media_path(photo["url"]).exists()
    assert client.delete(f"{URL}/me/photos/{photo['id']}", headers=headers).status_code == 404


@pytest.mark.parametrize(
    "filename, content, message",
    [
        ("virus.png", b"MZ\x90\x00 bukan gambar", "Hanya gambar JPG, PNG, atau WebP"),  # nama .png, isi bukan
        ("kosong.png", b"", "File kosong"),
        ("besar.png", PNG + b"\x00" * (2 * 1024 * 1024), "Ukuran maksimal 2 MB"),
        ("gambar.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "Hanya gambar JPG, PNG, atau WebP"),
    ],
)
def test_upload_validation(client, db_session, owner, filename, content, message):
    headers, _ = owner
    response = client.post(f"{URL}/me/photos", files={"file": (filename, content, "image/png")}, headers=headers)
    assert response.status_code == 422
    assert error_of(response)["details"] == {"file": message}
    assert client.get(f"{URL}/me/photos", headers=headers).json() == []
