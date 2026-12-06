"""Waktu lokal (WIB) dan batas "hari ini".

Database menyimpan waktu dalam UTC. Batas hari (reset keramaian pukul 00:00, SDD 7.3, dan
"hari ini" pada itinerary) memakai zona waktu lokal LOCAL_UTC_OFFSET_HOURS.
"""

from datetime import date, datetime, time, timedelta, timezone

from app.core.config import settings


def local_tz() -> timezone:
    return timezone(timedelta(hours=settings.LOCAL_UTC_OFFSET_HOURS))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def local_today() -> date:
    return datetime.now(local_tz()).date()


def day_start_utc(day: date) -> datetime:
    """Pukul 00:00 waktu lokal pada `day`, dalam UTC."""
    return datetime.combine(day, time.min, tzinfo=local_tz()).astimezone(timezone.utc)


def crowd_fresh_since(now: datetime | None = None) -> datetime:
    """Data keramaian sebelum waktu ini dianggap belum diperbarui (SDD 7.3):
    lebih dari CROWD_STALE_HOURS jam, atau dari hari sebelumnya (direset 00:00)."""
    now = now or utc_now()
    local_midnight = day_start_utc(now.astimezone(local_tz()).date())
    return max(now - timedelta(hours=settings.CROWD_STALE_HOURS), local_midnight)


def as_utc(value: datetime) -> datetime:
    """SQLite menyimpan waktu tanpa zona (UTC); Postgres dengan zona."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
