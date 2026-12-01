import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.models.business import Business, BusinessStatus
from app.models.home import Category
from app.models.user import User, UserRole
from tests.test_auth import login, register

API = "/api/v1/businesses"


def headers_for(client, email="tester@example.com"):
    register(client, email=email)
    token = login(client, email=email).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def user_id(db, email="tester@example.com"):
    return db.scalar(select(User.id).where(User.email == email))


@pytest.fixture()
def categories(db_session):
    db_session.add_all(
        [Category(id=1, name="Kuliner", slug="kuliner"), Category(id=2, name="Oleh-oleh", slug="oleh-oleh")]
    )
    db_session.commit()


FORM = {
    "name": "  Warung   Sate Pak Made ",
    "category_id": 1,
    "description": "  Sate lilit khas Bali  \n\n\n\n  buka 08.00-21.00 ",
    "address": "Jl. Pantai Kuta No. 5",
    "contact": "0812-3456-7890",
}


def business_rows(db):
    return db.scalar(select(func.count()).select_from(Business))


def reject_all(db, reason="Data tidak lengkap"):
    db.execute(
        update(Business)
        .where(Business.status == BusinessStatus.PENDING)
        .values(
            status=BusinessStatus.REJECTED,
            reject_reason=reason,
            reviewed_at=datetime.now(timezone.utc),
        )
    )
    db.commit()


def test_requires_login(client, categories):
    assert client.post(API, json=FORM).status_code == 401
    assert client.get(f"{API}/me").status_code == 401
    assert client.get(f"{API}/me/{uuid.uuid4()}").status_code == 401


def test_submit_and_check_status(client, db_session, categories):
    headers = headers_for(client)

    before = client.get(f"{API}/me", headers=headers).json()
    assert before == {"can_apply": True, "items": []}

    r = client.post(API, json=FORM, headers=headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "PENDING"
    assert body["name"] == "Warung Sate Pak Made"
    assert body["description"] == "Sate lilit khas Bali\n\nbuka 08.00-21.00"
    assert body["category"] == {"id": 1, "name": "Kuliner", "slug": "kuliner"}
    assert body["contact"] == "0812-3456-7890"
    assert body["reject_reason"] is None and body["reviewed_at"] is None
    assert body["destination_id"] is None
    assert "owner_id" not in body and "reviewed_by" not in body

    mine = client.get(f"{API}/me", headers=headers).json()
    assert mine["can_apply"] is False
    assert [b["id"] for b in mine["items"]] == [body["id"]]

    detail = client.get(f"{API}/me/{body['id']}", headers=headers)
    assert detail.status_code == 200 and detail.json() == body

    row = db_session.get(Business, uuid.UUID(body["id"]))
    assert row.owner_id == user_id(db_session)


def test_only_one_pending_or_approved(client, db_session, categories):
    headers = headers_for(client)
    assert client.post(API, json=FORM, headers=headers).status_code == 201

    r = client.post(API, json={**FORM, "name": "Usaha Kedua"}, headers=headers)
    assert r.status_code == 409
    assert business_rows(db_session) == 1

    db_session.execute(update(Business).values(status=BusinessStatus.APPROVED))
    db_session.commit()
    assert client.post(API, json={**FORM, "name": "Usaha Ketiga"}, headers=headers).status_code == 409
    assert client.get(f"{API}/me", headers=headers).json()["can_apply"] is False


def test_rejected_is_final_but_can_apply_again(client, db_session, categories):
    headers = headers_for(client)
    first = client.post(API, json=FORM, headers=headers).json()
    reject_all(db_session)

    mine = client.get(f"{API}/me", headers=headers).json()
    assert mine["can_apply"] is True
    assert mine["items"][0]["status"] == "REJECTED"
    assert mine["items"][0]["reject_reason"] == "Data tidak lengkap"
    assert mine["items"][0]["reviewed_at"]

    # Tidak ada endpoint untuk mengubah pengajuan.
    assert client.patch(f"{API}/me/{first['id']}", json={"name": "X"}, headers=headers).status_code == 405
    assert client.put(f"{API}/me/{first['id']}", json=FORM, headers=headers).status_code == 405

    second = client.post(API, json={**FORM, "name": "Warung Sate Baru"}, headers=headers)
    assert second.status_code == 201
    items = client.get(f"{API}/me", headers=headers).json()["items"]
    assert [b["name"] for b in items] == ["Warung Sate Baru", "Warung Sate Pak Made"]  # terbaru dulu
    assert [b["status"] for b in items] == ["PENDING", "REJECTED"]


def test_cannot_see_other_users_business(client, db_session, categories):
    owner = headers_for(client, "owner@example.com")
    other = headers_for(client, "other@example.com")
    created = client.post(API, json=FORM, headers=owner).json()

    assert client.get(f"{API}/me/{created['id']}", headers=other).status_code == 404
    assert client.get(f"{API}/me", headers=other).json() == {"can_apply": True, "items": []}
    assert client.get(f"{API}/me/{uuid.uuid4()}", headers=owner).status_code == 404
    assert client.get(f"{API}/me/bukan-uuid", headers=owner).status_code == 422
    # Pengajuan user lain tidak menghalangi user ini mengajukan.
    assert client.post(API, json=FORM, headers=other).status_code == 201


def test_user_cannot_set_status_or_owner(client, db_session, categories):
    headers = headers_for(client)
    sneaky = {
        **FORM,
        "status": "APPROVED",
        "owner_id": str(uuid.uuid4()),
        "destination_id": str(uuid.uuid4()),
        "reviewed_by": str(uuid.uuid4()),
    }
    body = client.post(API, json=sneaky, headers=headers).json()
    assert body["status"] == "PENDING" and body["destination_id"] is None
    row = db_session.get(Business, uuid.UUID(body["id"]))
    assert row.owner_id == user_id(db_session) and row.reviewed_by is None


@pytest.mark.parametrize(
    "change",
    [
        {"name": ""},
        {"name": "  ab "},
        {"name": "x" * 151},
        {"name": "<script>alert(1)</script>"},
        {"category_id": 0},
        {"category_id": "kuliner"},
        {"contact": "hubungi saya"},
        {"contact": "123"},
        {"description": "x" * (settings.BUSINESS_DESCRIPTION_MAX_LENGTH + 1)},
        {"address": "x" * 501},
    ],
)
def test_validation(client, db_session, categories, change):
    headers = headers_for(client)
    r = client.post(API, json={**FORM, **change}, headers=headers)
    assert r.status_code == 422, (change, r.text)
    assert business_rows(db_session) == 0


def test_missing_required_fields_and_unknown_category(client, db_session, categories):
    headers = headers_for(client)
    assert client.post(API, json={"category_id": 1}, headers=headers).status_code == 422
    assert client.post(API, json={"name": "Warung"}, headers=headers).status_code == 422
    r = client.post(API, json={**FORM, "category_id": 99}, headers=headers)
    assert r.status_code == 422 and r.json()["detail"] == "Kategori tidak ditemukan"
    # Field opsional boleh kosong / tidak dikirim.
    minimal = client.post(
        API, json={"name": "Warung Kopi", "category_id": 2, "contact": "  ", "address": None},
        headers=headers,
    )
    assert minimal.status_code == 201, minimal.text
    assert minimal.json()["contact"] is None and minimal.json()["description"] is None


@pytest.mark.parametrize("role", [UserRole.PENGELOLA, UserRole.ADMIN])
def test_pengelola_and_admin_forbidden(client, db_session, categories, redis_client, role):
    headers = headers_for(client)
    db_session.execute(update(User).values(role=role))
    db_session.commit()
    redis_client.flushall()  # buang cache user supaya role baru terbaca
    headers = {"Authorization": f"Bearer {login(client).json()['access_token']}"}

    assert client.post(API, json=FORM, headers=headers).status_code == 403
    assert client.get(f"{API}/me", headers=headers).status_code == 403


def test_database_enforces_one_active_business(db_session, categories):
    """Jaring pengaman kalau dua request lolos pengecekan bersamaan."""
    user = User(name="Budi", email="budi@example.com", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.add(Business(owner_id=user.id, category_id=1, name="Satu"))
    db_session.commit()

    db_session.add(Business(owner_id=user.id, category_id=1, name="Dua"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # REJECTED tidak dihitung.
    db_session.add(
        Business(owner_id=user.id, category_id=1, name="Lama", status=BusinessStatus.REJECTED,
                 reject_reason="Tidak sesuai")
    )
    db_session.commit()


def test_business_rate_limited(client, db_session, categories, monkeypatch):
    headers = headers_for(client)
    monkeypatch.setattr(settings, "BUSINESS_RATE_LIMIT", 3)
    codes = [client.get(f"{API}/me", headers=headers).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
