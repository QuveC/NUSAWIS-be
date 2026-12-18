"""Riwayat perubahan (SDD 4.1 audit, 4.4 "semua modul yang menulis data").

Dicatat di transaksi yang sama dengan perubahannya, jadi riwayat tidak mungkin tertinggal
atau tercatat untuk perubahan yang gagal. Yang dicatat: tulis data oleh Admin, Pengelola,
dan Pelaku Usaha. Data pribadi wisatawan (rating, favorit, itinerary) dan log pengunjung
tidak dicatat di sini.
"""

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.system import AuditLog


def to_json(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (uuid.UUID,)):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_json(v) for v in value]
    return value


def snapshot(obj: Any, fields) -> dict:
    return {field: to_json(getattr(obj, field)) for field in fields}


def diff(before: dict | None, after: dict | None) -> dict:
    """{field: {"old": ..., "new": ...}} hanya untuk field yang berubah."""
    before, after = before or {}, after or {}
    changes = {}
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old != new:
            changes[key] = {"old": old, "new": new}
    return changes


def record(
    db: Session,
    *,
    entity_type: str,
    entity_id: Any,
    action: str,
    actor_id: uuid.UUID | None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    """Tambah satu baris audit (tanpa commit). UPDATE tanpa perubahan tidak dicatat."""
    changes = diff(before, after)
    if action == "UPDATE" and not changes:
        return
    db.add(
        AuditLog(
            entity_type=entity_type,
            entity_id=str(entity_id),
            action=action,
            actor_id=actor_id,
            diff=changes or None,
        )
    )
