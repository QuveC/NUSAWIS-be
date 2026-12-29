from datetime import date, datetime, time, timedelta, timezone

from app.core.config import settings


def local_tz() -> timezone:
    return timezone(timedelta(hours=settings.LOCAL_UTC_OFFSET_HOURS))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def local_today() -> date:
    return datetime.now(local_tz()).date()


def day_start_utc(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=local_tz()).astimezone(timezone.utc)


def crowd_fresh_since(now: datetime | None = None) -> datetime:
    now = now or utc_now()
    local_midnight = day_start_utc(now.astimezone(local_tz()).date())
    return max(now - timedelta(hours=settings.CROWD_STALE_HOURS), local_midnight)


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
