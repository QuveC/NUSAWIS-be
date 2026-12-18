"""Log pencarian & kunjungan anonim (SDD 4.4 "event asinkron", 5.5 UU PDP).

Request publik hanya menambah satu catatan ke antrean Redis (cepat, tidak menyentuh tabel
log). Antrean dipindah ke database secara bertahap: saat panjangnya mencapai
STATS_FLUSH_BATCH, dan setiap kali dashboard KPI dibuka. Kalau Redis bermasalah, catatan
dibuang diam-diam: statistik tidak boleh membuat pencarian gagal.

Yang dicatat tanpa user_id dan tanpa IP.
"""

import json
import logging
import uuid
from datetime import date, datetime

import redis
from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.core.clock import local_today, utc_now
from app.core.config import settings
from app.core.redis import get_redis
from app.models.system import SearchLog, VisitLog

logger = logging.getLogger(__name__)
QUEUE_KEY = "stats:queue"


def _push(event: dict) -> int:
    try:
        return int(get_redis().rpush(QUEUE_KEY, json.dumps(event, separators=(",", ":"))))
    except redis.RedisError as exc:
        logger.warning("Statistik tidak tercatat: %s", exc)
        return 0


def _event_base() -> dict:
    return {"day": local_today().isoformat(), "at": utc_now().isoformat()}


def record_search(keyword: str | None, filters: dict, result_count: int, page: int) -> int:
    clean_filters = {k: v for k, v in filters.items() if v not in (None, (), [], "")}
    return _push(
        {
            "kind": "search",
            "keyword": keyword,
            "filters": clean_filters or None,
            "result_count": result_count,
            "page": page,
            **_event_base(),
        }
    )


def record_visit(destination_id: uuid.UUID) -> int:
    return _push({"kind": "visit", "destination_id": str(destination_id), **_event_base()})


def flush(db: Session, max_batches: int = 50) -> int:
    """Pindahkan antrean ke tabel search_logs / visit_logs. Return jumlah catatan."""
    moved = 0
    client = get_redis()
    for _ in range(max_batches):
        try:
            pipe = client.pipeline(transaction=True)
            pipe.lrange(QUEUE_KEY, 0, settings.STATS_FLUSH_BATCH - 1)
            pipe.ltrim(QUEUE_KEY, settings.STATS_FLUSH_BATCH, -1)
            raw, _ = pipe.execute()
        except redis.RedisError as exc:
            logger.warning("Antrean statistik tidak bisa dibaca: %s", exc)
            break
        if not raw:
            break
        searches, visits = [], []
        for item in raw:
            try:
                event = json.loads(item)
                common = {
                    "day": date.fromisoformat(event["day"]),
                    "created_at": datetime.fromisoformat(event["at"]),
                }
                if event["kind"] == "search":
                    searches.append(
                        {
                            "keyword": event.get("keyword"),
                            "filters": event.get("filters"),
                            "result_count": int(event.get("result_count") or 0),
                            "page": int(event.get("page") or 1),
                            **common,
                        }
                    )
                elif event["kind"] == "visit":
                    visits.append({"destination_id": uuid.UUID(event["destination_id"]), **common})
            except (ValueError, KeyError, TypeError):
                continue  # catatan rusak dilewati
        try:
            if searches:
                db.execute(insert(SearchLog), searches)
            if visits:
                db.execute(insert(VisitLog), visits)
            db.commit()
        except Exception as exc:  # mis. destinasi sudah dihapus permanen (FK)
            db.rollback()
            logger.warning("Statistik gagal disimpan (%s catatan dibuang): %s", len(raw), exc)
            continue
        moved += len(searches) + len(visits)
    return moved


def maybe_flush(db: Session, queue_length: int) -> None:
    if queue_length >= settings.STATS_FLUSH_BATCH:
        try:
            flush(db, max_batches=1)
        except Exception as exc:  # jangan pernah menggagalkan request publik
            db.rollback()
            logger.warning("Flush statistik gagal: %s", exc)
