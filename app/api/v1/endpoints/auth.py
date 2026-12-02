"""POST /auth/register, /auth/login, /auth/logout (SDD 8.2)."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_session_claims
from app.core.config import settings
from app.core.rate_limit import limit_login_attempts
from app.schemas.common import Message
from app.schemas.user import LoginRequest, RegisterRequest, UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Auth"])


def _cookie_options() -> dict:
    # SDD ADR-03: httpOnly (tidak bisa dibaca JavaScript), Secure (hanya HTTPS), SameSite.
    return {
        "key": settings.COOKIE_NAME,
        "httponly": True,
        "secure": settings.COOKIE_SECURE,
        "samesite": settings.COOKIE_SAMESITE,
        "path": "/",
    }


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, summary="Daftar akun")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Akun baru selalu ber-role USER. Email yang sudah terdaftar -> 409."""
    return auth_service.register(db, payload)


@router.post(
    "/login",
    response_model=UserOut,
    summary="Login (sesi disimpan di cookie)",
    dependencies=[Depends(limit_login_attempts)],
)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    """Kalau berhasil, server menyetel cookie `access_token` (httpOnly). Browser otomatis
    mengirimnya di request berikutnya; frontend tidak perlu menyimpan token.

    Dibatasi 10 percobaan / menit per IP, dan akun dikunci 15 menit setelah 5x gagal.
    """
    user, token, _ = auth_service.login(db, payload.email, payload.password)
    response.set_cookie(value=token, max_age=settings.SESSION_EXPIRE_MINUTES * 60, **_cookie_options())
    return user


@router.post("/logout", response_model=Message, summary="Logout")
def logout(response: Response, claims: dict = Depends(get_session_claims)):
    """Sesi dicabut di server dan cookie dihapus."""
    auth_service.logout(claims)
    response.delete_cookie(**_cookie_options())
    return Message(message="Berhasil logout")
