"""Tingkat keramaian (SDD 7.3 [D-04]). Fungsi murni (ADR-05): tanpa database.

    current_visitors = max(0, total IN - total OUT)      (dihitung dari log hari ini)
    rasio = current_visitors / capacity
    SEPI   : rasio < ambang SEDANG (default 0.40)
    SEDANG : ambang SEDANG <= rasio <= ambang RAMAI (default 0.75)
    RAMAI  : rasio > ambang RAMAI

Ambang bisa diubah Admin (system_settings "crowd_thresholds"). Kapasitas kosong = keramaian
tidak dihitung (level None).
"""

from dataclasses import dataclass

from app.core.config import settings
from app.models.destination import CrowdLevel
from app.models.operations import VisitType


@dataclass(frozen=True)
class Thresholds:
    sedang: float
    ramai: float

    @classmethod
    def default(cls) -> "Thresholds":
        return cls(settings.CROWD_SEDANG_RATIO, settings.CROWD_RAMAI_RATIO)


class TooManyOut(ValueError):
    """Pengunjung keluar melebihi pengunjung yang masih di dalam (SDD 7.3: ditolak 409)."""


def current_visitors(total_in: int, total_out: int) -> int:
    return max(0, total_in - total_out)


def apply_visit(current: int, visit_type: VisitType, count: int) -> int:
    """Jumlah pengunjung di dalam setelah satu input masuk/keluar."""
    if visit_type == VisitType.IN:
        return current + count
    if count > current:
        raise TooManyOut(current)
    return current - count


def crowd_ratio(current: int, capacity: int | None) -> float | None:
    if not capacity or capacity <= 0:
        return None
    return current / capacity


def crowd_level(current: int, capacity: int | None, thresholds: Thresholds | None = None) -> CrowdLevel | None:
    ratio = crowd_ratio(current, capacity)
    if ratio is None:
        return None
    thresholds = thresholds or Thresholds.default()
    if ratio < thresholds.sedang:
        return CrowdLevel.SEPI
    if ratio <= thresholds.ramai:
        return CrowdLevel.SEDANG
    return CrowdLevel.RAMAI
