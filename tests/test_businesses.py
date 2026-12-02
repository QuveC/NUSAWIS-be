"""POST /businesses dan GET /businesses/me."""

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.models.business import Business, BusinessStatus
from app.models.destination import Category
from app.models.user import User, UserRole
from tests.helpers import API, auth_headers, error_of

URL = f"{API}/businesses"

FORM = {
    "name": "  Warung   Sate Pak Made ",
    "category_id": 1,
    "description": "  Sate lilit khas Bali  \n\n\n\n  buka 08.00-21.00 ",
    "address": "Jl. Pantai Kuta No. 5",
    "contact": "0812-3456-7890",
}


@pytest.fixture()
def categories(db_session):
    db_session.add_all(
        [Category(id=1, name="Kuliner", slug="kuliner"), Category(id=2, name="Akomodasi", slug="akomodasi")]
    )
    db_session.commit()


def business_rows(db) -> int:
    return db.scalar(select(func.count()).select_from(Business))


def reject_pending(db, reason="Data tidak lengkap"):
    """Pengelola menolak semua pengajuan PENDING (fitur Pengelola belum dibuat)."""
    db.execute(
        update(Business)
        .where(Business.status == BusinessStatus.PENDING)
        .values(status=BusinessStatus.REJECTED, reject_reason=reason, reviewed_at=datetime.now(timezone.utc))
    )
    db.commit()


def test_requires_login_and_user_role(client, db_session, categories):
    assert client.post(URL, json=FORM).status_code == 401
    assert client.get(f"{URL}/me").status_code == 401
    for i, role in enumerate([UserRole.PENGELOLA, UserRole.ADMIN]):  # SDD 9.1
        headers = auth_headers(client, f"staf{i}@example.com", role=role, db=db_session)
        assert client.post(URL, json=FORM, headers=headers).status_code == 403
        assert client.get(f"{URL}/me", headers=headers).status_code == 403


def test_submit_and_check_status(client, db_session, categories):
    headers = auth_headers(client)
    r = client.get(f"{URL}/me", headers=headers)
    assert r.status_code == 404 and error_of(r)["message"] == "Belum ada pengajuan usaha"

    r = client.post(URL, json=FORM, headers=headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "PENDING"
    assert body["name"] == "Warung Sate Pak Made"
    assert body["description"] == "Sate lilit khas Bali\n\nbuka 08.00-21.00"
    assert body["category"] == {"id": 1, "name": "Kuliner", "slug": "kuliner"}
    assert body["reject_reason"] is None and body["destination_id"] is None
    assert "owner_id" not in body and "reviewed_by" not in body

    assert client.get(f"{URL}/me", headers=headers).json() == body


def test_only_one_pending_or_approved_business(client, db_session, categories):
    headers = auth_headers(client)
    assert client.post(URL, json=FORM, headers=headers).status_code == 201
    r = client.post(URL, json={**FORM, "name": "Usaha Kedua"}, headers=headers)
    assert r.status_code == 409 and error_of(r)["code"] == "CONFLICT"

    db_session.execute(update(Business).values(status=BusinessStatus.APPROVED))
    db_session.commit()
    assert client.post(URL, json={**FORM, "name": "Usaha Ketiga"}, headers=headers).status_code == 409
    assert business_rows(db_session) == 1


def test_rejected_is_final_but_user_can_apply_again(client, db_session, categories):
    headers = auth_headers(client)
    client.post(URL, json=FORM, headers=headers)
    reject_pending(db_session)

    status = client.get(f"{URL}/me", headers=headers).json()
    assert status["status"] == "REJECTED" and status["reject_reason"] == "Data tidak lengkap"
    assert status["reviewed_at"]

    r = client.post(URL, json={**FORM, "name": "Warung Sate Baru"}, headers=headers)
    assert r.status_code == 201
    latest = client.get(f"{URL}/me", headers=headers).json()  # yang terbaru
    assert latest["name"] == "Warung Sate Baru" and latest["status"] == "PENDING"


def test_user_cannot_set_status_or_owner(client, db_session, categories):
    headers = auth_headers(client)
    sneaky = {**FORM, "status": "APPROVED", "owner_id": str(uuid.uuid4()), "destination_id": str(uuid.uuid4())}
    body = client.post(URL, json=sneaky, headers=headers).json()
    assert body["status"] == "PENDING" and body["destination_id"] is None
    owner = db_session.scalar(select(User.id).where(User.email == "tester@example.com"))
    assert db_session.get(Business, uuid.UUID(body["id"])).owner_id == owner


@pytest.mark.parametrize(
    "change, field",
    [
        ({"name": ""}, "name"),
        ({"name": "  ab "}, "name"),
        ({"name": "x" * 151}, "name"),
        ({"name": "<script>alert(1)</script>"}, "name"),
        ({"category_id": 0}, "category_id"),
        ({"category_id": 99}, "category_id"),  # tidak ada di tabel categories
        ({"contact": "hubungi saya"}, "contact"),
        ({"description": "x" * (settings.BUSINESS_DESCRIPTION_MAX_LENGTH + 1)}, "description"),
        ({"address": "x" * 501}, "address"),
    ],
)
def test_validation(client, db_session, categories, change, field):
    r = client.post(URL, json={**FORM, **change}, headers=auth_headers(client))
    assert r.status_code == 422
    error = error_of(r)
    assert error["code"] == "VALIDATION_FAILED" and field in error["details"], error
    assert business_rows(db_session) == 0


def test_optional_fields_may_be_empty(client, db_session, categories):
    r = client.post(
        URL, json={"name": "Warung Kopi", "category_id": 2, "contact": "  "}, headers=auth_headers(client)
    )
    assert r.status_code == 201, r.text
    assert r.json()["contact"] is None and r.json()["description"] is None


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

    db_session.add(  # REJECTED tidak dihitung
        Business(owner_id=user.id, category_id=1, name="Lama", status=BusinessStatus.REJECTED, reject_reason="X")
    )
    db_session.commit()
