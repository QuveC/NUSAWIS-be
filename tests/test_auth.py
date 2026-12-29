"""Register, login (cookie), logout, profil, ganti password, format error."""

import jwt
import pytest

from app.core.cache import user_cache_key
from app.core.config import settings
from app.core.security import hash_password
from app.models.user import User, UserRole
from tests.helpers import API, PASSWORD, auth_headers, error_of, login, register


def test_register_login_and_profile_with_cookie(client):
    r = register(client)
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "USER"
    assert "password_hash" not in r.json()

    r = login(client)
    assert r.status_code == 200
    assert r.json()["email"] == "tester@example.com"
    assert "access_token" not in r.json()  # token tidak dikirim di body (SDD ADR-03)

    cookie = r.headers["set-cookie"].lower()
    assert "access_token=" in cookie
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie

    # Cookie otomatis dikirim client di request berikutnya.
    me = client.get(f"{API}/users/me")
    assert me.status_code == 200 and me.json()["email"] == "tester@example.com"


def test_bearer_header_also_accepted(client):
    headers = auth_headers(client)
    assert client.get(f"{API}/users/me").status_code == 401  # cookie sudah dikosongkan
    assert client.get(f"{API}/users/me", headers=headers).status_code == 200


def test_register_validation(client):
    r = register(client, password="lemah")
    assert r.status_code == 422
    error = error_of(r)
    assert error["code"] == "VALIDATION_FAILED"
    assert "password" in error["details"]

    r = register(client, role="ADMIN")  # field role tidak boleh diisi
    assert r.status_code == 422 and "role" in error_of(r)["details"]


def test_register_duplicate_email(client):
    register(client)
    r = register(client, email="TESTER@example.com")
    assert r.status_code == 409
    assert error_of(r) == {"code": "CONFLICT", "message": "Email sudah terdaftar", "details": {}}


def test_seeded_test_domain_account_can_login(client, db_session):
    """Akun dummy `@nusawis.test` sudah ada di database tim: login dan semua respons harus jalan."""
    db_session.add(
        User(name="Admin Dummy", email="admin@nusawis.test", password_hash=hash_password(PASSWORD), role=UserRole.ADMIN)
    )
    db_session.commit()

    assert login(client, email="Admin@NUSAWIS.test", password="Salah#1234").status_code == 401
    r = login(client, email=" Admin@NUSAWIS.test ")
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/users/me").json()["email"] == "admin@nusawis.test"
    accounts = client.get(f"{API}/users")
    assert accounts.status_code == 200, accounts.text
    assert "admin@nusawis.test" in [u["email"] for u in accounts.json()["data"]]


def test_register_still_rejects_test_domain(client):
    r = register(client, email="baru@nusawis.test")
    assert r.status_code == 422 and "email" in error_of(r)["details"]


@pytest.mark.parametrize("email", ["bukan-email", "a@b", "a@@nusawis.test", "a@localhost", "a@kantor.local", ""])
def test_login_rejects_invalid_email(client, email):
    r = login(client, email=email)
    assert r.status_code == 422 and "email" in error_of(r)["details"]


def test_wrong_password_and_unknown_email_same_message(client):
    register(client)
    wrong = login(client, password="Salah#1234")
    unknown = login(client, email="tidakada@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert error_of(wrong)["message"] == error_of(unknown)["message"] == "Email atau password salah"


def test_account_locked_after_5_failed_logins(client):
    register(client)
    for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS):
        assert login(client, password="Salah#1234").status_code == 401
    r = login(client)  # password benar pun ditolak selama dikunci
    assert r.status_code == 429
    assert error_of(r)["code"] == "TOO_MANY_REQUESTS"
    assert int(r.headers["Retry-After"]) > 0


def test_login_rate_limited_per_ip(client):
    for _ in range(settings.LOGIN_RATE_LIMIT):
        login(client, email="siapa@example.com")
    assert login(client, email="siapa@example.com").status_code == 429


def test_logout_revokes_session_and_clears_cookie(client):
    register(client)
    token = login(client).cookies["access_token"]

    r = client.post(f"{API}/auth/logout")
    assert r.status_code == 200
    assert 'access_token=""' in r.headers["set-cookie"] or "max-age=0" in r.headers["set-cookie"].lower()

    # Token lama tidak bisa dipakai lagi walaupun belum kedaluwarsa.
    r = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_change_password_ends_all_sessions(client):
    headers = auth_headers(client)
    r = client.post(
        f"{API}/users/me/password",
        json={"current_password": PASSWORD, "new_password": "Baru#56789"},
        headers=headers,
    )
    assert r.status_code == 200
    assert client.get(f"{API}/users/me", headers=headers).status_code == 401
    assert login(client, password="Baru#56789").status_code == 200  # cookie sesi baru

    r = client.post(
        f"{API}/users/me/password",
        json={"current_password": "Salah#1234", "new_password": "Lagi#567890"},
    )
    assert r.status_code == 400 and error_of(r)["message"] == "Password lama salah"


def test_update_profile_refreshes_cache(client, redis_client):
    headers = auth_headers(client)
    client.get(f"{API}/users/me", headers=headers)  # data user masuk cache
    r = client.patch(f"{API}/users/me", json={"name": "Nama Baru"}, headers=headers)
    assert r.status_code == 200 and r.json()["name"] == "Nama Baru"
    assert client.get(f"{API}/users/me", headers=headers).json()["name"] == "Nama Baru"
    assert redis_client.exists(user_cache_key(r.json()["id"]))


def test_invalid_or_missing_token(client):
    r = client.get(f"{API}/users/me")
    assert r.status_code == 401 and error_of(r)["code"] == "UNAUTHORIZED"

    forged = jwt.encode({"sub": "x"}, "kunci-lain-yang-bukan-milik-server-0123456789", algorithm="HS256")
    r = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


def test_endpoints_outside_sdd_do_not_exist(client):
    for path in ("/auth/refresh", "/auth/logout-all", "/auth/token", "/home"):
        method = client.get if path == "/home" else client.post
        r = method(f"{API}{path}")
        assert r.status_code == 404, path
        assert error_of(r)["code"] == "NOT_FOUND"
