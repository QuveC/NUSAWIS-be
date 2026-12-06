"""Pengaturan sistem yang dikelola Admin (SDD 6.1: data dasar "ambang keramaian")."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.cache import RECO_CACHE_NAMESPACE, invalidate_namespace
from app.core.clock import as_utc, crowd_fresh_since
from app.models.destination import CrowdStatus, Destination
from app.models.system import SystemSetting
from app.services import audit
from app.services.crowd_rules import Thresholds, crowd_level

CROWD_KEY = "crowd_thresholds"


def get_crowd_thresholds(db: Session) -> Thresholds:
    row = db.get(SystemSetting, CROWD_KEY)
    default = Thresholds.default()
    if row is None or not isinstance(row.value, dict):
        return default
    try:
        return Thresholds(float(row.value["sedang"]), float(row.value["ramai"]))
    except (KeyError, TypeError, ValueError):
        return default


def set_crowd_thresholds(db: Session, actor_id: uuid.UUID, sedang: float, ramai: float) -> Thresholds:
    """Simpan ambang baru lalu hitung ulang level keramaian yang masih segar hari ini."""
    try:
        before = get_crowd_thresholds(db)
        row = db.get(SystemSetting, CROWD_KEY)
        value = {"sedang": sedang, "ramai": ramai}
        if row is None:
            db.add(SystemSetting(key=CROWD_KEY, value=value, updated_by=actor_id))
        else:
            row.value, row.updated_by = value, actor_id
        thresholds = Thresholds(sedang, ramai)

        fresh_since = crowd_fresh_since()
        rows = db.execute(
            select(CrowdStatus, Destination.capacity).join(
                Destination, Destination.id == CrowdStatus.destination_id
            )
        ).all()
        for crowd, capacity in rows:
            if as_utc(crowd.updated_at) < fresh_since:
                continue
            level = crowd_level(crowd.current_visitors, capacity, thresholds)
            if level is not None:
                crowd.level = level
        audit.record(
            db,
            entity_type="setting",
            entity_id=CROWD_KEY,
            action="UPDATE",
            actor_id=actor_id,
            before={"sedang": before.sedang, "ramai": before.ramai},
            after=value,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    invalidate_namespace("search")
    invalidate_namespace(RECO_CACHE_NAMESPACE)
    return thresholds
