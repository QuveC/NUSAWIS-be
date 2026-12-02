"""Password (bcrypt) dan token sesi (JWT)."""

import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import settings

# bcrypt hanya membaca 72 byte pertama; password yang lebih panjang ditolak di schema.
BCRYPT_MAX_BYTES = 72


# ---------------- Password ----------------


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    data = password.encode("utf-8")
    if len(data) > BCRYPT_MAX_BYTES:
        return False
    try:
        return bcrypt.checkpw(data, password_hash.encode("utf-8"))
    except ValueError:
        return False


# Hash palsu supaya login dengan email yang tidak terdaftar butuh waktu yang sama
# dengan email terdaftar (orang tidak bisa menebak email mana yang terdaftar dari waktu respons).
_DUMMY_HASH = hash_password(uuid.uuid4().hex)


def fake_verify_password() -> None:
    bcrypt.checkpw(b"dummy-password", _DUMMY_HASH.encode("utf-8"))


# ---------------- Token sesi (JWT) ----------------


def create_session_token(user_id, role: str) -> tuple[str, dict]:
    """Buat JWT sesi. Return (token, isi token)."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "jti": uuid.uuid4().hex,  # ID unik token, dipakai saat logout
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": now.timestamp(),  # float supaya pencabutan sesi (ganti password) presisi
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.SESSION_EXPIRE_MINUTES)).timestamp()),
    }
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return token, payload


def decode_session_token(token: str) -> dict:
    """Cek tanda tangan, masa berlaku, penerbit, dan penerima token.

    Raise jwt.PyJWTError kalau token tidak valid.
    """
    return jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],  # algoritma dikunci, mencegah alg=none
        audience=settings.JWT_AUDIENCE,
        issuer=settings.JWT_ISSUER,
        options={"require": ["exp", "iat", "nbf", "sub", "jti", "iss", "aud"]},
    )
