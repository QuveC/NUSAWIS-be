"""Rating & ulasan wisata.

- Satu rating per (user, destinasi): memberi rating lagi = mengubah rating lama.
- Hanya destinasi PUBLISHED yang bisa diberi rating & dilihat ulasannya.
- avg_rating & rating_count di tabel destinations dihitung ulang dalam transaksi yang
  sama dengan perubahan rating, dengan baris destinasi dikunci (FOR UPDATE) supaya
  rating bersamaan dari banyak user tetap menghasilkan angka yang benar.
- Detail destinasi tidak di-cache, jadi langsung menampilkan rating terbaru. Daftar &
  ringkasan home di-cache Redis, jadi rating di sana menyusul setelah TTL cache habis
  (maks. beberapa menit). Sengaja tidak menghapus cache tiap ada rating supaya cache
  home tidak terus-menerus kosong saat banyak user memberi rating.
"""

import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.crud import crud_rating
from app.schemas.rating import MyRating, MyRatingStatus, RatingIn, ReviewOut, ReviewPage
from app.schemas.user import UserOut
from app.services.home_service import decode_cursor, encode_cursor

CURSOR_KIND = "reviews"

DESTINATION_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="Destinasi tidak ditemukan"
)
LOGIN_REQUIRED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Login untuk melihat semua ulasan",
    headers={"WWW-Authenticate": "Bearer"},
)


def _status(
    destination_id: uuid.UUID, avg_rating: Decimal, rating_count: int, rating=None
) -> MyRatingStatus:
    return MyRatingStatus(
        destination_id=destination_id,
        avg_rating=float(avg_rating),
        rating_count=rating_count,
        my_rating=(
            MyRating(score=rating.score, comment=rating.comment, created_at=rating.created_at)
            if rating is not None
            else None
        ),
    )


def get_my_rating(db: Session, user_id: uuid.UUID, destination_id: uuid.UUID) -> MyRatingStatus:
    summary = crud_rating.get_summary(db, destination_id)
    if summary is None:
        raise DESTINATION_NOT_FOUND
    rating = crud_rating.get_by_user(db, user_id, destination_id)
    return _status(destination_id, *summary, rating)


def set_rating(
    db: Session, user_id: uuid.UUID, destination_id: uuid.UUID, payload: RatingIn
) -> MyRatingStatus:
    """Beri rating baru atau ubah rating lama (idempoten untuk isi yang sama)."""
    try:
        if not crud_rating.lock_destination(db, destination_id, only_published=True):
            raise DESTINATION_NOT_FOUND
        crud_rating.upsert(db, user_id, destination_id, payload.score, payload.comment)
        summary = crud_rating.refresh_summary(db, destination_id)
        db.commit()
    except IntegrityError:
        # Mis. user terhapus di tengah request (FK gagal).
        db.rollback()
        raise DESTINATION_NOT_FOUND
    except Exception:
        db.rollback()
        raise
    rating = crud_rating.get_by_user(db, user_id, destination_id)
    return _status(destination_id, *summary, rating)


def delete_rating(
    db: Session, user_id: uuid.UUID, destination_id: uuid.UUID
) -> MyRatingStatus:
    """Idempoten. Destinasi yang sudah tidak PUBLISHED tetap bisa dihapus ratingnya."""
    try:
        if not crud_rating.lock_destination(db, destination_id, only_published=False):
            raise DESTINATION_NOT_FOUND
        crud_rating.remove(db, user_id, destination_id)
        summary = crud_rating.refresh_summary(db, destination_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _status(destination_id, *summary)


def get_review_page(
    db: Session,
    destination_id: uuid.UUID,
    user: UserOut | None,
    *,
    limit: int,
    cursor: str | None,
) -> ReviewPage:
    """Ulasan satu destinasi, terbaru dulu.

    - User login : cursor pagination penuh.
    - Tamu       : hanya halaman pertama (maks. REVIEW_PAGE_SIZE), tanpa cursor;
                   `locked=True` kalau masih ada ulasan lain.
    """
    guest = user is None
    if guest:
        if cursor:
            raise LOGIN_REQUIRED
        limit = min(limit, settings.REVIEW_PAGE_SIZE)

    if crud_rating.get_summary(db, destination_id) is None:
        raise DESTINATION_NOT_FOUND

    after = decode_cursor(cursor, CURSOR_KIND) if cursor else None
    # Ambil limit+1 baris: baris ekstra hanya penanda "masih ada halaman berikutnya".
    rows = crud_rating.list_reviews(db, destination_id, limit=limit + 1, after=after)
    has_more = len(rows) > limit
    rows = rows[:limit]

    total = None
    if cursor is None:
        total = crud_rating.count_reviews(db, destination_id) if has_more else len(rows)

    next_cursor = None
    if has_more and not guest:
        next_cursor = encode_cursor(CURSOR_KIND, [rows[-1].created_at, rows[-1].id])

    return ReviewPage(
        items=[ReviewOut.model_validate(row, from_attributes=True) for row in rows],
        total=total,
        limit=limit,
        has_more=has_more and not guest,
        next_cursor=next_cursor,
        locked=guest and has_more,
    )
