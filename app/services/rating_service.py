"""Beri rating wisata (SDD 4.4, 5.3, 7.4).

- Satu rating per user per wisata: memberi rating lagi = mengubah rating lama.
- Hanya wisata PUBLISHED yang bisa dirating dan dilihat ulasannya.
- Setiap rating dibuat/diubah, avg_rating, rating_count, dan quality_score (fuzzy)
  destinasi dihitung ulang dalam transaksi yang sama.
"""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import invalidate_user_recommendations
from app.core.errors import NotFound
from app.crud import crud_rating
from app.schemas.rating import DestinationRatingSummary, RatingIn, RatingOut, RatingResult, ReviewOut
from app.services.fuzzy_rating import quality_score

DESTINATION_NOT_FOUND = "Destinasi tidak ditemukan"


def rate_destination(
    db: Session, user_id: uuid.UUID, destination_id: uuid.UUID, payload: RatingIn
) -> tuple[RatingResult, bool]:
    """Simpan rating. Return (hasil, True kalau rating baru / False kalau mengubah)."""
    try:
        # 1. Kunci destinasi supaya rating bersamaan dihitung bergantian.
        if not crud_rating.lock_published_destination(db, destination_id):
            raise NotFound(DESTINATION_NOT_FOUND)
        is_new = crud_rating.get_by_user(db, user_id, destination_id) is None

        # 2. Simpan rating, lalu 3. hitung ulang ringkasan destinasi.
        crud_rating.upsert(db, user_id, destination_id, payload.score, payload.comment)
        avg_rating, rating_count = crud_rating.summarize(db, destination_id)
        score = quality_score(float(avg_rating), rating_count)
        crud_rating.save_summary(db, destination_id, avg_rating, rating_count, score)
        db.commit()
    except IntegrityError:
        db.rollback()  # mis. destinasi terhapus di tengah proses (foreign key gagal)
        raise NotFound(DESTINATION_NOT_FOUND)
    except Exception:
        db.rollback()
        raise
    invalidate_user_recommendations(user_id)  # SDD 4.4

    rating = crud_rating.get_by_user(db, user_id, destination_id)
    result = RatingResult(
        rating=RatingOut(score=rating.score, comment=rating.comment, created_at=rating.created_at),
        destination=DestinationRatingSummary(
            id=destination_id,
            avg_rating=float(avg_rating),
            rating_count=rating_count,
            quality_score=score,
        ),
    )
    return result, is_new


def public_name(name: str) -> str:
    """Nama yang aman ditampilkan ke publik: "Budi Santoso" -> "Budi S."."""
    first, *rest = name.split()
    return f"{first} {rest[-1][0].upper()}." if rest else first


def list_reviews(db: Session, slug: str, viewer_id: uuid.UUID | None, *, page: int, per_page: int) -> dict:
    """Ulasan satu wisata PUBLISHED untuk publik (bentuk Page[ReviewOut])."""
    destination_id = crud_rating.published_id_by_slug(db, slug)
    if destination_id is None:
        raise NotFound(DESTINATION_NOT_FOUND)
    rows = crud_rating.list_reviews(db, destination_id, page=page, per_page=per_page)
    return {
        "data": [
            ReviewOut(
                id=rating.id,
                user_name=public_name(name),
                score=rating.score,
                comment=rating.comment,
                created_at=rating.created_at,
                is_mine=rating.user_id == viewer_id,
            )
            for rating, name in rows
        ],
        "meta": {"page": page, "per_page": per_page, "total": crud_rating.count_reviews(db, destination_id)},
    }


def recompute_all_quality_scores(db: Session) -> int:
    """Hitung ulang avg_rating, rating_count, dan quality_score SEMUA destinasi.

    Untuk perawatan, bukan endpoint: dipakai sekali setelah kolom quality_score
    ditambahkan (sql/005) atau setelah data rating diisi langsung lewat SQL.
    Return jumlah destinasi yang diperbarui.
    """
    try:
        destination_ids = crud_rating.all_destination_ids(db)
        for destination_id in destination_ids:
            avg_rating, rating_count = crud_rating.summarize(db, destination_id)
            score = quality_score(float(avg_rating), rating_count)
            crud_rating.save_summary(db, destination_id, avg_rating, rating_count, score)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return len(destination_ids)
