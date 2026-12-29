"""Upload & kelola foto wisata (Admin, dan Pengelola untuk wisata miliknya)."""

from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.models.operations import DestinationManager
from app.models.user import User, UserRole
from tests.helpers import API, PHOTO_COVER, PHOTO_SECOND, auth_headers, error_of, seed_destinations

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def media_path(url: str) -> Path:
    return Path(settings.MEDIA_ROOT) / url.removeprefix(settings.MEDIA_BASE_URL + "/")


def pengelola_for(client, db, destination):
    headers = auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db)
    uid = db.scalar(select(User.id).where(User.email == "pengelola@example.com"))
    db.add(DestinationManager(user_id=uid, destination_id=destination.id))
    db.commit()
    return headers


def test_upload_becomes_cover_and_is_served(client, db_session):
    dests = seed_destinations(db_session)
    dest = dests[1]  # belum punya foto
    headers = pengelola_for(client, db_session, dest)
    path = f"{API}/destinations/{dest.id}/photos"

    response = client.post(path, files={"file": ("x.png", PNG, "image/png")}, data={"caption": "Pintu masuk"}, headers=headers)
    assert response.status_code == 201, response.text
    photo = response.json()
    assert photo["url"].startswith("http://testserver/media/destinations/") and photo["sort_order"] == 0
    assert media_path(photo["url"]).read_bytes() == PNG

    served = client.get(photo["url"].removeprefix("http://testserver"))
    assert served.status_code == 200 and served.content == PNG
    assert served.headers["x-content-type-options"] == "nosniff"

    detail = client.get(f"{API}/destinations/{dest.slug}").json()
    assert [p["url"] for p in detail["photos"]] == [photo["url"]]
    cover = next(d for d in client.get(f"{API}/destinations", params={"per_page": 50}).json()["data"] if d["slug"] == dest.slug)
    assert cover["cover_photo_url"] == photo["url"]  # cache pencarian dibuang


def test_update_and_delete_photo(client, db_session):
    dests = seed_destinations(db_session)
    dest = dests[0]  # sudah punya 2 foto (URL luar)
    headers = pengelola_for(client, db_session, dest)
    path = f"{API}/destinations/{dest.id}/photos"

    photos = client.get(path, headers=headers).json()
    assert [p["url"] for p in photos][0] == PHOTO_COVER
    uploaded = client.post(path, files={"file": ("x.png", PNG, "image/png")}, headers=headers).json()
    assert uploaded["sort_order"] == 2  # tanpa sort_order: paling belakang
    moved = client.patch(f"{path}/{uploaded['id']}", json={"sort_order": 0, "caption": "  Pantai  "}, headers=headers).json()
    assert (moved["id"], moved["sort_order"], moved["caption"]) == (uploaded["id"], 0, "Pantai")  # jadi sampul, id tetap
    detail = client.get(f"{API}/destinations/{dest.slug}").json()
    assert [p["url"] for p in detail["photos"]] == [uploaded["url"], PHOTO_COVER, PHOTO_SECOND]
    back = client.patch(f"{path}/{uploaded['id']}", json={"sort_order": 99}, headers=headers).json()
    assert (back["id"], back["sort_order"]) == (uploaded["id"], 2)  # posisi dibatasi ke ujung

    assert client.delete(f"{path}/{uploaded['id']}", headers=headers).status_code == 204
    assert not media_path(uploaded["url"]).exists()
    # Foto dengan URL luar dihapus dari database tanpa menyentuh file apa pun
    assert client.delete(f"{path}/{photos[0]['id']}", headers=headers).status_code == 204
    assert len(client.get(path, headers=headers).json()) == 1
    assert client.delete(f"{API}/destinations/{dests[1].id}/photos/{photos[1]['id']}", headers=headers).status_code == 404


def test_photo_id_is_stable_and_order_has_no_gap(client, db_session):
    dest = seed_destinations(db_session)[0]  # sudah punya 2 foto
    headers = pengelola_for(client, db_session, dest)
    path = f"{API}/destinations/{dest.id}/photos"
    first, second = client.get(path, headers=headers).json()
    middle = client.post(
        path, files={"file": ("x.png", PNG, "image/png")}, data={"sort_order": 1}, headers=headers
    ).json()
    photos = client.get(path, headers=headers).json()
    assert [(p["id"], p["sort_order"]) for p in photos] == [(first["id"], 0), (middle["id"], 1), (second["id"], 2)]

    assert client.delete(f"{path}/{first['id']}", headers=headers).status_code == 204
    # Klik hapus dua kali: yang kedua 404, bukan menghapus foto berikutnya
    assert client.delete(f"{path}/{first['id']}", headers=headers).status_code == 404
    photos = client.get(path, headers=headers).json()
    assert [(p["id"], p["sort_order"]) for p in photos] == [(middle["id"], 0), (second["id"], 1)]


def test_photo_access_and_limits(client, db_session, monkeypatch):
    dests = seed_destinations(db_session)
    headers = pengelola_for(client, db_session, dests[0])
    other = f"{API}/destinations/{dests[1].id}/photos"
    assert client.post(other, files={"file": ("x.png", PNG, "image/png")}, headers=headers).status_code == 404
    user = auth_headers(client, "user@example.com")
    assert client.get(f"{API}/destinations/{dests[0].id}/photos", headers=user).status_code == 403

    monkeypatch.setattr(settings, "DESTINATION_MAX_PHOTOS", 2)  # sudah ada 2 foto
    full = client.post(f"{API}/destinations/{dests[0].id}/photos", files={"file": ("x.png", PNG, "image/png")}, headers=headers)
    assert full.status_code == 409

    monkeypatch.setattr(settings, "DESTINATION_MAX_PHOTOS", 20)
    bad = client.post(f"{API}/destinations/{dests[0].id}/photos", files={"file": ("x.png", b"GIF89a", "image/png")}, headers=headers)
    assert bad.status_code == 422 and "file" in error_of(bad)["details"]
