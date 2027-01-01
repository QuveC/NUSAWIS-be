import redis
from sqlalchemy import func, select

from app.core.clock import local_today
from app.core.config import settings
from app.models.operations import DestinationManager
from app.models.system import SearchLog, VisitLog
from app.models.user import User, UserRole
from app.services import stats_service
from tests.helpers import API, auth_headers, seed_destinations


def rows(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_search_and_visit_are_queued_then_flushed(client, db_session, redis_client):
    seed_destinations(db_session)
    client.get(f"{API}/destinations", params={"q": "  Pantai  Batu ", "category_id": 1})
    client.get(f"{API}/destinations", params={"q": "pantai batu", "category_id": 1})
    client.get(f"{API}/destinations", params={"q": "tidakada"})
    client.get(f"{API}/destinations/wisata-00")
    assert redis_client.llen(stats_service.QUEUE_KEY) == 4
    assert rows(db_session, SearchLog) == 0

    assert stats_service.flush(db_session) == 4
    logs = db_session.scalars(select(SearchLog).order_by(SearchLog.id)).all()
    assert [(log.keyword, log.result_count) for log in logs] == [("pantai batu", 1), ("pantai batu", 1), ("tidakada", 0)]
    assert logs[0].filters["category_id"] == 1 and logs[0].day == local_today()
    assert not hasattr(SearchLog, "user_id") and not hasattr(SearchLog, "ip")
    assert rows(db_session, VisitLog) == 1
    assert redis_client.llen(stats_service.QUEUE_KEY) == 0


def test_queue_flushes_itself_when_full(client, db_session, monkeypatch):
    seed_destinations(db_session)
    monkeypatch.setattr(settings, "STATS_FLUSH_BATCH", 3)
    for _ in range(3):
        client.get(f"{API}/destinations/wisata-01")
    assert rows(db_session, VisitLog) == 3


def test_stats_never_break_public_pages(client, db_session, monkeypatch):
    seed_destinations(db_session)

    def broken(*args, **kwargs):
        raise redis.ConnectionError("Redis mati")

    monkeypatch.setattr(stats_service, "get_redis", lambda: type("R", (), {"rpush": broken})())
    assert client.get(f"{API}/destinations/wisata-01").status_code == 200


def test_admin_kpi(client, db_session):
    dests = seed_destinations(db_session)
    admin = auth_headers(client, "admin@example.com", role=UserRole.ADMIN, db=db_session)
    for slug in ("wisata-00", "wisata-00", "wisata-01"):
        client.get(f"{API}/destinations/{slug}")
    client.get(f"{API}/destinations", params={"q": "pantai"})
    client.get(f"{API}/destinations", params={"q": "pantai", "page": 2})
    client.get(f"{API}/destinations", params={"q": "gunung salju"})
    client.post(f"{API}/destinations/{dests[0].id}/visitor-logs", json={"type": "IN", "count": 12}, headers=admin)

    kpi = client.get(f"{API}/dashboard/kpi", params={"days": 7}, headers=admin).json()
    assert kpi["scope"] == "all" and len(kpi["views_per_day"]) == 7
    assert kpi["views_per_day"][-1] == {"date": local_today().isoformat(), "count": 3}
    assert [(t["slug"], t["views"]) for t in kpi["top_destinations"]] == [("wisata-00", 2), ("wisata-01", 1)]
    assert kpi["visitors_per_day"][-1]["count"] == 12

    admin_part = kpi["admin"]
    assert admin_part["destinations_by_status"] == {"DRAFT": 1, "VERIFIED": 0, "PUBLISHED": 25}
    assert admin_part["published_by_category"] == {"Objek Wisata": 15, "Kuliner": 10, "Akomodasi": 0}
    assert admin_part["users_by_role"] == {"ADMIN": 1}
    assert admin_part["searches_per_day"][-1]["count"] == 2
    assert admin_part["top_keywords"] == [{"keyword": "gunung salju", "count": 1}, {"keyword": "pantai", "count": 1}]
    assert admin_part["zero_result_keywords"] == [{"keyword": "gunung salju", "count": 1}]

    assert client.get(f"{API}/dashboard/kpi", params={"days": 91}, headers=admin).status_code == 422


def test_deleted_destination_leaves_ranking(client, db_session):
    dests = seed_destinations(db_session)
    admin = auth_headers(client, "admin@example.com", role=UserRole.ADMIN, db=db_session)
    for slug in ("wisata-00", "wisata-00", "wisata-01"):
        client.get(f"{API}/destinations/{slug}")
    assert client.delete(f"{API}/destinations/{dests[0].id}", headers=admin).status_code in (200, 204)

    kpi = client.get(f"{API}/dashboard/kpi", params={"days": 7}, headers=admin).json()
    assert [t["slug"] for t in kpi["top_destinations"]] == ["wisata-01"]
    assert kpi["views_per_day"][-1]["count"] == 3


def test_pengelola_kpi_is_scoped(client, db_session):
    dests = seed_destinations(db_session)
    headers = auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db_session)
    uid = db_session.scalar(select(User.id).where(User.email == "pengelola@example.com"))
    db_session.add(DestinationManager(user_id=uid, destination_id=dests[1].id))
    db_session.commit()
    client.get(f"{API}/destinations/wisata-00")
    client.get(f"{API}/destinations/wisata-01")
    user = auth_headers(client, "user@example.com")
    client.post(f"{API}/destinations/{dests[1].id}/ratings", json={"score": 4}, headers=user)

    kpi = client.get(f"{API}/dashboard/kpi", headers=headers).json()
    assert kpi["scope"] == "managed" and kpi["admin"] is None
    assert [t["slug"] for t in kpi["top_destinations"]] == ["wisata-01"]
    assert kpi["ratings"] == {"total": 1, "average": 4.0, "new_in_period": 1}
    assert client.get(f"{API}/dashboard/kpi", headers=user).status_code == 403
