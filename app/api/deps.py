import uuid
from collections.abc import Callable
from dataclasses import dataclass

import jwt
from fastapi import Depends
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.errors import Forbidden, ServiceUnavailable, Unauthorized
from app.core.security import decode_session_token
from app.core.token_store import is_token_revoked
from app.crud import crud_business, crud_user
from app.models.user import UserRole
from app.schemas.user import UserOut

session_cookie = APIKeyCookie(name=settings.COOKIE_NAME, auto_error=False)
bearer_token = HTTPBearer(auto_error=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_claims(
    cookie: str | None = Depends(session_cookie),
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_token),
) -> dict:
    token = cookie or (bearer.credentials if bearer else None)
    if not token:
        raise Unauthorized("Silakan login terlebih dahulu")
    try:
        claims = decode_session_token(token)
    except jwt.PyJWTError:
        raise Unauthorized("Sesi tidak valid atau sudah kedaluwarsa, silakan login ulang")
    if is_token_revoked(claims):
        raise Unauthorized("Sesi sudah berakhir, silakan login ulang")
    return claims


def get_current_user(
    claims: dict = Depends(get_session_claims), db: Session = Depends(get_db)
) -> UserOut:
    try:
        user = crud_user.get_cached(db, uuid.UUID(claims["sub"]))
    except ValueError:
        user = None
    if user is None:
        raise Unauthorized("Sesi tidak valid, silakan login ulang")
    if not user.is_active:
        raise Forbidden("Akun tidak aktif")
    return user


def get_optional_user(
    cookie: str | None = Depends(session_cookie),
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_token),
    db: Session = Depends(get_db),
) -> UserOut | None:
    token = cookie or (bearer.credentials if bearer else None)
    if not token:
        return None
    try:
        claims = decode_session_token(token)
        if is_token_revoked(claims):
            return None
        user = crud_user.get_cached(db, uuid.UUID(claims["sub"]))
    except (jwt.PyJWTError, ValueError, ServiceUnavailable):
        return None
    if user is None or not user.is_active:
        return None
    return user


def require_roles(*roles: UserRole) -> Callable[..., UserOut]:
    def check_role(user: UserOut = Depends(get_current_user)) -> UserOut:
        if user.role not in roles:
            raise Forbidden("Fitur ini tidak tersedia untuk peran akun kamu")
        return user

    return check_role


only_user = require_roles(UserRole.USER)

pengelola_or_admin = require_roles(UserRole.PENGELOLA, UserRole.ADMIN)


@dataclass(frozen=True)
class BusinessOwner:
    user: UserOut
    business_id: uuid.UUID


def business_owner(user: UserOut = Depends(only_user), db: Session = Depends(get_db)) -> BusinessOwner:
    business = crud_business.get_approved_by_owner(db, user.id)
    if business is None:
        raise Forbidden("Fitur ini untuk Pelaku Usaha: usaha kamu belum disetujui")
    return BusinessOwner(user=user, business_id=business.id)


only_admin = require_roles(UserRole.ADMIN)
