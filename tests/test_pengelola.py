"""Fitur Pengelola: input pengunjung, keramaian, statistik, dashboard, update info wisata."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.clock import crowd_fresh_since, day_start_utc, local_today
from app.models.destination import CrowdLevel, CrowdStatus, DataStatus, Destination
from app.models.operations import DestinationManager, VisitorLog, VisitType
from app.models.user import User, UserRole
from app.services.crowd_rules import TooManyOut, apply_visit, crowd_level
from tests.helpers import API, auth_headers, error_of, seed_destinations

DEST = f"{API}/destinations"
DASH = f"{API}/dashboard"


def pengelola(client, db, email="pengelola@example.com", destinations=()):
    headers = auth_headers(client, email, role=UserRole.PENGELOLA, db=db)
    user_id = db.scalar(select(User.id).where(User.email == email))
    db.add_all([DestinationManager(user_id=user_id, destination_id=d.id) for d in destinations])
    db.commit()
    return headers


def admin(client, db):
    return auth_headers(client, "admin@example.com", role=UserRole.ADMIN, db=db)


def visit(client, headers, destination, visit_type, count):
    return client.post(
        f"{DEST}/{destination.id}/visitor-logs", json={"type": visit_type, "count": count}, headers=headers
    )


def crowd_row(db, destination):
    db.expire_all()
    return db.get(CrowdStatus, destination.id)


# ---------------- Aturan (fungsi murni) ----------------


@pytest.mark.parametrize(
    "current, capacity, level",
    [
        (0, 100, CrowdLevel.SEPI),
        (39, 100, CrowdLevel.SEPI),
        (40, 100, CrowdLevel.SEDANG),
        (75, 100, CrowdLevel.SEDANG),
        (76, 100, CrowdLevel.RAMAI),
        (150, 100, CrowdLevel.RAMAI),
        (10, None, None),  # kapasitas kosong = tidak dihitung
    ],
)
def test_crowd_level_thresholds(current, capacity, level):
    assert crowd_level(current, capacity) == level


def test_apply_visit_rejects_too_many_out():
    assert apply_visit(10, VisitType.IN, 5) == 15
    assert apply_visit(10, VisitType.OUT, 10) == 0
    with pytest.raises(TooManyOut):
        apply_visit(10, VisitType.OUT, 11)


def test_crowd_data_resets_at_local_midnight():
    midnight = day_start_utc(local_today())
    assert crowd_fresh_since(midnight + timedelta(hours=2)) == midnight  # 6 jam lalu = kemarin
    later = midnight + timedelta(hours=10)
    assert crowd_fresh_since(later) == later - timedelta(hours=6)


# ---------------- Akses ----------------


def test_access_requires_pengelola_or_admin(client, db_session):
    dest = seed_destinations(db_session)[0]
    assert visit(client, {}, dest, "IN", 1).status_code == 401
    user = auth_headers(client)
    assert visit(client, user, dest, "IN", 1).status_code == 403
    assert client.get(f"{DASH}/stats", headers=user).status_code == 403
    assert client.patch(f"{DEST}/{dest.id}", json={"contact": "0812345678"}, headers=user).status_code == 403


def test_pengelola_only_reaches_own_destinations(client, db_session):
    dests = seed_destinations(db_session)
    mine, other = dests[0], dests[1]
    headers = pengelola(client, db_session, destinations=[mine])

    assert visit(client, headers, mine, "IN", 1).status_code == 201
    for response in (
        visit(client, headers, other, "IN", 1),
        client.get(f"{DEST}/{other.id}/visitor-logs", headers=headers),
        client.get(f"{DEST}/{other.id}/visitor-stats", headers=headers),
        client.patch(f"{DEST}/{other.id}", json={"contact": "0812345678"}, headers=headers),
        client.get(f"{DASH}/destinations/{other.id}", headers=headers),
        visit(client, headers, type("X", (), {"id": uuid.uuid4()}), "IN", 1),
    ):
        assert response.status_code == 404
        assert error_of(response)["message"] == "Destinasi tidak ditemukan"

    # Admin boleh ke semua wisata
    assert visit(client, admin(client, db_session), other, "IN", 1).status_code == 201


# ---------------- Input pengunjung & keramaian ----------------


def test_visitor_in_out_updates_crowd(client, db_session):
    dest = seed_destinations(db_session)[0]  # kapasitas 100
    headers = pengelola(client, db_session, destinations=[dest])

    response = visit(client, headers, dest, "IN", 50)
    assert response.status_code == 201
    crowd = response.json()["crowd"]
    assert crowd | {"updated_at": None} == {
        "current_visitors": 50,
        "today_in": 50,
        "today_out": 0,
        "capacity": 100,
        "ratio": 0.5,
        "level": "SEDANG",
        "updated_at": None,
    }
    assert crowd_row(db_session, dest).level == CrowdLevel.SEDANG

    response = visit(client, headers, dest, "OUT", 60)
    assert response.status_code == 409
    assert "melebihi" in error_of(response)["message"]

    crowd = visit(client, headers, dest, "OUT", 20).json()["crowd"]
    assert crowd["current_visitors"] == 30 and crowd["level"] == "SEPI"
    row = crowd_row(db_session, dest)
    assert (row.current_visitors, row.level) == (30, CrowdLevel.SEPI)
    assert len(db_session.scalars(select(VisitorLog)).all()) == 2  # OUT yang ditolak tidak tersimpan

    # Terlihat publik: detail & filter keramaian (cache pencarian dibuang)
    public = client.get(f"{DEST}/{dest.slug}").json()["crowd"]
    assert public["level"] == "SEPI" and public["current_visitors"] == 30
    slugs = [d["slug"] for d in client.get(DEST, params={"crowd_level": "SEPI"}).json()["data"]]
    assert dest.slug in slugs
    visit(client, headers, dest, "IN", 70)  # 100 / 100 -> RAMAI
    slugs = [d["slug"] for d in client.get(DEST, params={"crowd_level": "SEPI"}).json()["data"]]
    assert dest.slug not in slugs


def test_visitor_validation(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = pengelola(client, db_session, destinations=[dest])
    for body in ({"type": "MASUK", "count": 1}, {"type": "IN", "count": 0}, {"type": "IN", "count": 10_001}, {"type": "IN"}):
        response = client.post(f"{DEST}/{dest.id}/visitor-logs", json=body, headers=headers)
        assert response.status_code == 422


def test_capacity_empty_means_crowd_not_computed(client, db_session):
    dest = seed_destinations(db_session)[0]
    db_session.execute(update(Destination).where(Destination.id == dest.id).values(capacity=None))
    db_session.add(CrowdStatus(destination_id=dest.id, level=CrowdLevel.RAMAI, current_visitors=5))
    db_session.commit()
    headers = pengelola(client, db_session, destinations=[dest])

    crowd = visit(client, headers, dest, "IN", 10).json()["crowd"]
    assert crowd["current_visitors"] == 10 and crowd["level"] is None and crowd["ratio"] is None
    assert crowd_row(db_session, dest) is None  # data lama tidak ditampilkan lagi


def test_yesterdays_visitors_are_not_counted(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = pengelola(client, db_session, destinations=[dest])
    yesterday = day_start_utc(local_today()) - timedelta(hours=1)
    db_session.add(VisitorLog(destination_id=dest.id, type=VisitType.IN, count=80, recorded_at=yesterday))
    db_session.commit()

    assert visit(client, headers, dest, "OUT", 1).status_code == 409  # hari ini masih 0
    assert visit(client, headers, dest, "IN", 5).json()["crowd"]["current_visitors"] == 5


# ---------------- Riwayat & statistik ----------------


def test_visitor_logs_and_stats(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = pengelola(client, db_session, destinations=[dest])
    today = local_today()
    yesterday = day_start_utc(today) - timedelta(hours=2)
    db_session.add(VisitorLog(destination_id=dest.id, type=VisitType.IN, count=7, recorded_at=yesterday))
    db_session.commit()
    visit(client, headers, dest, "IN", 10)
    visit(client, headers, dest, "OUT", 4)

    logs = client.get(f"{DEST}/{dest.id}/visitor-logs", headers=headers).json()
    assert logs["meta"]["total"] == 2
    assert [(log["type"], log["count"]) for log in logs["data"]] == [("OUT", 4), ("IN", 10)]
    assert logs["data"][0]["recorded_by"]["name"] == "Tester"
    old = client.get(
        f"{DEST}/{dest.id}/visitor-logs", params={"date": (today - timedelta(days=1)).isoformat()}, headers=headers
    ).json()
    assert [(log["count"], log["recorded_by"]) for log in old["data"]] == [(7, None)]

    stats = client.get(f"{DEST}/{dest.id}/visitor-stats", headers=headers).json()
    assert stats["start"] == (today - timedelta(days=6)).isoformat() and len(stats["days"]) == 7
    assert (stats["total_in"], stats["total_out"]) == (17, 4)
    assert stats["days"][-1] == {"date": today.isoformat(), "total_in": 10, "total_out": 4}
    assert stats["days"][-2]["total_in"] == 7

    too_long = {"start": (today - timedelta(days=40)).isoformat(), "end": today.isoformat()}
    assert client.get(f"{DEST}/{dest.id}/visitor-stats", params=too_long, headers=headers).status_code == 422
    reversed_range = {"start": today.isoformat(), "end": (today - timedelta(days=1)).isoformat()}
    assert client.get(f"{DEST}/{dest.id}/visitor-stats", params=reversed_range, headers=headers).status_code == 422


# ---------------- Dashboard ----------------


def test_dashboard_for_pengelola_and_admin(client, db_session):
    dests = seed_destinations(db_session)
    draft = next(d for d in dests if d.status == DataStatus.DRAFT)
    headers = pengelola(client, db_session, destinations=[dests[0], dests[1], draft])
    visit(client, headers, dests[0], "IN", 80)  # RAMAI
    visit(client, headers, dests[1], "IN", 10)  # SEPI
    visit(client, admin(client, db_session), dests[5], "IN", 3)  # bukan milik pengelola

    stats = client.get(f"{DASH}/stats", headers=headers).json()
    assert stats == {
        "scope": "managed",
        "destinations": 3,
        "today_in": 90,
        "today_out": 0,
        "current_visitors": 90,
        "crowd_levels": {"SEPI": 1, "SEDANG": 0, "RAMAI": 1, "unknown": 1},  # draft tanpa kapasitas
        "businesses_pending": 0,
    }

    admin_stats = client.get(f"{DASH}/stats", headers=admin(client, db_session)).json()
    assert admin_stats["scope"] == "all" and admin_stats["destinations"] == len(dests)
    assert admin_stats["today_in"] == 93

    listing = client.get(f"{DASH}/destinations", headers=headers).json()
    assert listing["meta"]["total"] == 3
    names = [d["name"] for d in listing["data"]]
    assert names == sorted(names)
    by_slug = {d["slug"]: d for d in listing["data"]}
    assert by_slug[draft.slug]["status"] == "DRAFT"
    assert by_slug["wisata-00"]["crowd"]["level"] == "RAMAI"

    detail = client.get(f"{DASH}/destinations/{draft.id}", headers=headers).json()
    assert detail["status"] == "DRAFT" and detail["crowd_today"]["current_visitors"] == 0


# ---------------- Update info wisata ----------------


def test_update_destination_info(client, db_session):
    dest = seed_destinations(db_session)[1]  # harga 10.000 - 15.000
    headers = pengelola(client, db_session, destinations=[dest])
    client.get(DEST, params={"max_price": 5_000})  # isi cache pencarian

    response = client.patch(
        f"{DEST}/{dest.id}",
        json={
            "description": "  Pantai   tenang \n\n\n\n untuk keluarga ",
            "contact": "0812-0000-1111",
            "open_hours": {"Setiap_Hari": "08:00-17:00"},
            "price_min": 0,
            "price_max": 5_000,
            "facilities": ["Parkir", " Toilet ", "Parkir"],
            "lat": -8.1234567,
            "lng": 112.5,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["description"] == "Pantai tenang\n\nuntuk keluarga"
    assert body["open_hours"] == {"setiap_hari": "08:00-17:00"}
    assert body["facilities"] == ["Parkir", "Toilet"]
    assert (body["price_min"], body["price_max"]) == (0, 5_000)
    assert body["lat"] == -8.123457
    assert body["name"] == dest.name and body["status"] == "PUBLISHED"

    db_session.expire_all()
    assert db_session.get(Destination, dest.id).updated_by is not None
    # Cache pencarian dibuang: perubahan harga langsung terlihat
    slugs = [d["slug"] for d in client.get(DEST, params={"max_price": 5_000}).json()["data"]]
    assert dest.slug in slugs


@pytest.mark.parametrize(
    "body, field",
    [
        ({"price_max": 1_000}, "price_max"),  # lebih kecil dari price_min 10.000
        ({"name": "Ganti Nama"}, "name"),  # wewenang Admin
        ({"status": "DRAFT"}, "status"),
        ({"address": None}, "address"),
        ({"contact": "bukan nomor"}, "contact"),
        ({"lat": 100}, "lat"),
        ({"capacity": 0}, "capacity"),
        ({"facilities": ["<script>"]}, "facilities"),
    ],
)
def test_update_destination_validation(client, db_session, body, field):
    dest = seed_destinations(db_session)[1]
    headers = pengelola(client, db_session, destinations=[dest])
    response = client.patch(f"{DEST}/{dest.id}", json=body, headers=headers)
    assert response.status_code == 422
    assert field in error_of(response)["details"]


def test_capacity_change_recomputes_todays_level(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = pengelola(client, db_session, destinations=[dest])
    visit(client, headers, dest, "IN", 50)  # 50 / 100 SEDANG

    body = client.patch(f"{DEST}/{dest.id}", json={"capacity": 60}, headers=headers).json()
    assert body["crowd_today"]["level"] == "RAMAI"
    assert crowd_row(db_session, dest).level == CrowdLevel.RAMAI

    client.patch(f"{DEST}/{dest.id}", json={"capacity": None}, headers=headers)
    assert crowd_row(db_session, dest) is None
