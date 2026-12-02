"""Profil user (notulensi: "Profil User"; SDD modul users)."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.schemas.common import Message
from app.schemas.user import ChangePasswordRequest, UserOut, UserUpdate
from app.services import auth_service

router = APIRouter(prefix="/users", tags=["Profil"])


@router.get("/me", response_model=UserOut, summary="Lihat profil saya")
def read_me(user: UserOut = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut, summary="Ubah profil saya")
def update_me(payload: UserUpdate, user: UserOut = Depends(get_current_user), db: Session = Depends(get_db)):
    return auth_service.update_profile(db, user.id, payload)


@router.post("/me/password", response_model=Message, summary="Ganti password")
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: UserOut = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Setelah berhasil, semua sesi (di semua perangkat) berakhir dan user harus login ulang."""
    auth_service.change_password(db, user.id, payload)
    response.delete_cookie(settings.COOKIE_NAME, path="/")
    return Message(message="Password berhasil diubah, silakan login ulang")
