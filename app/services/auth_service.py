"""Register, login, logout, profil, dan ganti password."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, Forbidden, Unauthorized
from app.core.rate_limit import ensure_not_locked, record_failed_login, reset_failed_logins
from app.core.security import create_session_token, fake_verify_password, verify_password
from app.core.token_store import revoke_all_user_tokens, revoke_token
from app.crud import crud_user
from app.models.user import User
from app.schemas.user import ChangePasswordRequest, RegisterRequest, UserUpdate

WRONG_CREDENTIALS = "Email atau password salah"
EMAIL_TAKEN = "Email sudah terdaftar"


def register(db: Session, payload: RegisterRequest) -> User:
    if crud_user.get_by_email(db, payload.email):
        raise Conflict(EMAIL_TAKEN)
    try:
        return crud_user.create(db, payload)
    except IntegrityError:  # daftar bersamaan dengan email yang sama
        db.rollback()
        raise Conflict(EMAIL_TAKEN)


def login(db: Session, email: str, password: str) -> tuple[User, str, dict]:
    """Cek email & password. Return (user, token sesi, isi token).

    Pesan error sengaja sama untuk email tidak terdaftar dan password salah,
    supaya orang tidak bisa menebak email mana yang terdaftar.
    """
    ensure_not_locked(email)  # akun dikunci sementara setelah 5x gagal

    user = crud_user.get_by_email(db, email)
    if user is None:
        fake_verify_password()  # samakan waktu respons dengan email terdaftar
        record_failed_login(email)
        raise Unauthorized(WRONG_CREDENTIALS)
    if not verify_password(password, user.password_hash):
        record_failed_login(email)
        raise Unauthorized(WRONG_CREDENTIALS)

    reset_failed_logins(email)
    if not user.is_active:
        raise Forbidden("Akun tidak aktif")
    token, claims = create_session_token(user.id, user.role.value)
    return user, token, claims


def logout(token_claims: dict) -> None:
    revoke_token(token_claims)


def update_profile(db: Session, user_id, payload: UserUpdate) -> User:
    user = crud_user.get(db, user_id)
    if user is None:
        raise Unauthorized("Sesi tidak valid")
    return crud_user.update(db, user, payload)


def change_password(db: Session, user_id, payload: ChangePasswordRequest) -> None:
    """Ganti password lalu keluarkan user dari semua perangkat (harus login ulang)."""
    user = crud_user.get(db, user_id)
    if user is None:
        raise Unauthorized("Sesi tidak valid")
    if not verify_password(payload.current_password, user.password_hash):
        raise BadRequest("Password lama salah")
    if verify_password(payload.new_password, user.password_hash):
        raise BadRequest("Password baru tidak boleh sama dengan password lama")
    crud_user.set_password(db, user, payload.new_password)
    revoke_all_user_tokens(user.id)
