"""Itinerary & budget (SDD 7.7, 8.2)."""

import uuid
from datetime import date, time, timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.config import settings
from app.models.destination import CrowdLevel, DataStatus, Destination
from app.models.itinerary import Itinerary, ItineraryItem
from app.models.user import UserRole
from app.services.itinerary_rules import (
    CostLine,
    Slot,
    default_cost,
    find_conflicts,
    is_outside_open_hours,
    opening_ranges,
    summarize_budget,
)
from app.services.itinerary_service import local_today
from tests.helpers import API, auth_headers, error_of, seed_destinations, set_crowd

URL = f"{API}/itineraries"
MONDAY = date(2026, 12, 7)
SATURDAY = date(2026, 12, 12)
WEEKEND_HOURS = {"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}


def future(days: int = 7) -> str:
    return (local_today() + timedelta(days=days)).isoformat()


def new_itinerary(client, headers, *, days: int = 3, **extra):
    body = {"title": "Liburan", "start_date": future(7), "end_date": future(7 + days - 1), **extra}
    response = client.post(URL, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def put_items(client, headers, itinerary_id, items):
    return client.patch(f"{URL}/{itinerary_id}/items", json={"items": items}, headers=headers)


def item(destination, day_no=1, start=None, end=None, **extra) -> dict:
    body = {"destination_id": str(destination.id), "day_no": day_no, **extra}
    if start:
        body |= {"start_time": start, "end_time": end}
    return body


# ---------------- Aturan (fungsi murni) ----------------


@pytest.mark.parametrize(
    "price_min, price_max, expected",
    [(10_000, 20_000, 15_000), (0, 0, 0), (None, None, 0), (25_000, None, 25_000), (10_000, 10_001, 10_001)],
)
def test_default_cost_is_average_price(price_min, price_max, expected):
    assert default_cost(price_min, price_max) == expected


def test_find_conflicts_same_day_overlap_only():
    slots = [
        Slot(1, time(9), time(11)),
        Slot(1, time(11), time(12)),  # berimpit di ujung = tidak bentrok
        Slot(1, time(10), time(10, 30)),  # bentrok dengan item 0
        Slot(2, time(9), time(11)),  # hari lain
        Slot(1, None, None),  # tanpa jam
    ]
    assert find_conflicts(slots) == {2: 0}


def test_opening_hours_formats():
    assert opening_ranges(WEEKEND_HOURS, MONDAY) == [(time(8), time(17))]
    assert opening_ranges(WEEKEND_HOURS, SATURDAY) == [(time(7), time(18))]
    assert opening_ranges({"setiap_hari": "09:00-21:00", "catatan": "booking H-1"}, MONDAY) == [(time(9), time(21))]
    assert opening_ranges({"check_in": "14:00", "check_out": "12:00"}, MONDAY) is None  # tidak dikenal
    # Bentuk data lama di database
    old = {"senin-jumat": {"buka": "08:00", "tutup": "17:00"}, "sabtu": {"buka": "07:00", "tutup": "18:00"}}
    assert opening_ranges(old, MONDAY) == [(time(8), time(17))]
    assert opening_ranges(old, SATURDAY) == [(time(7), time(18))]
    assert opening_ranges({"setiap_hari": {"buka": "08:00"}}, MONDAY) is None  # tidak lengkap
    assert opening_ranges(None, MONDAY) is None
    # hari spesifik menimpa setiap_hari
    assert opening_ranges({"setiap_hari": "08:00-16:00", "senin": "tutup"}, MONDAY) == []


@pytest.mark.parametrize(
    "hours, day, start, end, outside",
    [
        (WEEKEND_HOURS, MONDAY, time(8), time(17), False),
        (WEEKEND_HOURS, MONDAY, time(7), time(9), True),
        (WEEKEND_HOURS, SATURDAY, time(7), time(9), False),
        ({"setiap_hari": "18:00-02:00"}, MONDAY, time(23), time(23, 30), False),  # lewat tengah malam
        ({"setiap_hari": "08:00-16:00", "senin": "tutup"}, MONDAY, None, None, True),  # tutup
        ({"check_in": "14:00"}, MONDAY, time(3), time(4), False),  # tidak diketahui -> tanpa peringatan
    ],
)
def test_outside_open_hours(hours, day, start, end, outside):
    assert is_outside_open_hours(hours, day, start, end) is outside


def test_summarize_budget_per_day_and_status():
    lines = [CostLine(1, 10_000), CostLine(1, 5_000), CostLine(3, 20_000)]
    result = summarize_budget(lines, num_people=2, num_days=3, budget_limit=60_000)
    assert result["per_person"] == 35_000
    assert result["total"] == 70_000
    assert result["status"] == "OVER" and result["remaining"] == -10_000
    assert [d["total"] for d in result["days"]] == [30_000, 0, 40_000]  # hari kosong tetap tampil
    assert summarize_budget(lines, num_people=1, num_days=3, budget_limit=None)["status"] is None


# ---------------- Akses ----------------


def test_requires_login_and_user_role(client, db_session):
    assert client.post(URL, json={}).status_code == 401
    assert client.get(URL).status_code == 401
    headers = auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db_session)
    assert client.get(URL, headers=headers).status_code == 403


def test_other_users_itinerary_is_404(client, db_session):
    dest = seed_destinations(db_session)[0]
    budi = auth_headers(client, "budi@example.com")
    sari = auth_headers(client, "sari@example.com")
    itinerary = new_itinerary(client, budi)
    path = f"{URL}/{itinerary['id']}"

    for response in (
        client.get(path, headers=sari),
        client.patch(path, json={"title": "Punya Sari"}, headers=sari),
        put_items(client, sari, itinerary["id"], [item(dest)]),
        client.get(f"{path}/budget", headers=sari),
        client.delete(path, headers=sari),
    ):
        assert response.status_code == 404
        assert error_of(response)["message"] == "Itinerary tidak ditemukan"
    assert client.get(path, headers=budi).json()["title"] == "Liburan"
    assert client.get(URL, headers=sari).json()["meta"]["total"] == 0


# ---------------- Buat / ubah / hapus ----------------


def test_create_itinerary(client, db_session):
    headers = auth_headers(client)
    body = new_itinerary(client, headers, days=3, num_people=2, budget_limit=500_000, title="  Ke   Pantai ")
    assert body["title"] == "Ke Pantai"
    assert body["num_days"] == 3 and body["num_people"] == 2
    assert body["estimated_budget"] == 0 and body["budget_status"] == "OK"
    assert body["items"] == [] and body["item_count"] == 0


@pytest.mark.parametrize(
    "change, field",
    [
        ({"start_date": (date.today() - timedelta(days=3)).isoformat()}, "start_date"),
        ({"end_date": "2000-01-01"}, "end_date"),  # sebelum tanggal mulai
        ({"end_date": future(7 + settings.ITINERARY_MAX_DAYS)}, "end_date"),  # terlalu lama
        ({"num_people": 0}, "num_people"),
        ({"budget_limit": -1}, "budget_limit"),
        ({"title": "   "}, "title"),
        ({"user_id": str(uuid.uuid4())}, "user_id"),  # field asing ditolak
    ],
)
def test_create_validation(client, change, field):
    headers = auth_headers(client)
    body = {"title": "Liburan", "start_date": future(7), "end_date": future(8), **change}
    response = client.post(URL, json=body, headers=headers)
    assert response.status_code == 422
    assert field in error_of(response)["details"]


def test_list_is_paginated_newest_first(client):
    headers = auth_headers(client)
    for title in ("A", "B", "C"):
        new_itinerary(client, headers, title=title)
    page = client.get(URL, params={"per_page": 2}, headers=headers).json()
    assert [i["title"] for i in page["data"]] == ["C", "B"]
    assert page["meta"] == {"page": 1, "per_page": 2, "total": 3}
    assert [i["title"] for i in client.get(URL, params={"page": 2, "per_page": 2}, headers=headers).json()["data"]] == ["A"]


def test_update_itinerary_and_num_people_recomputes_budget(client, db_session):
    dest = seed_destinations(db_session)[1]  # price 10.000 - 15.000 -> 12.500
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers, budget_limit=30_000)
    put_items(client, headers, itinerary["id"], [item(dest)])

    response = client.patch(f"{URL}/{itinerary['id']}", json={"num_people": 3}, headers=headers)
    assert response.status_code == 200
    assert response.json()["estimated_budget"] == 37_500
    assert response.json()["budget_status"] == "OVER"

    response = client.patch(f"{URL}/{itinerary['id']}", json={"budget_limit": None}, headers=headers)
    assert response.json()["budget_limit"] is None and response.json()["budget_status"] is None

    response = client.patch(f"{URL}/{itinerary['id']}", json={"title": None}, headers=headers)
    assert response.status_code == 422 and "title" in error_of(response)["details"]


def test_cannot_shorten_trip_below_scheduled_day(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers, days=3)
    put_items(client, headers, itinerary["id"], [item(dest, day_no=3)])

    response = client.patch(f"{URL}/{itinerary['id']}", json={"end_date": itinerary["start_date"]}, headers=headers)
    assert response.status_code == 422
    assert "hari ke-3" in error_of(response)["details"]["end_date"]

    # Menggeser tanggal tanpa mengubah lamanya tetap boleh
    response = client.patch(
        f"{URL}/{itinerary['id']}", json={"start_date": future(10), "end_date": future(12)}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["items"][0]["date"] == future(12)


def test_delete_itinerary_removes_items(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers)
    put_items(client, headers, itinerary["id"], [item(dest)])

    assert client.delete(f"{URL}/{itinerary['id']}", headers=headers).status_code == 204
    assert client.get(f"{URL}/{itinerary['id']}", headers=headers).status_code == 404
    assert db_session.scalar(select(func.count()).select_from(ItineraryItem)) == 0


def test_max_itineraries_per_user(client, monkeypatch):
    monkeypatch.setattr(settings, "ITINERARY_MAX_PER_USER", 2)
    headers = auth_headers(client)
    new_itinerary(client, headers)
    new_itinerary(client, headers)
    response = client.post(URL, json={"title": "X", "start_date": future(), "end_date": future()}, headers=headers)
    assert response.status_code == 409


# ---------------- Jadwal ----------------


def test_replace_items_with_default_and_custom_cost(client, db_session):
    dests = seed_destinations(db_session)
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers, days=2, num_people=2)

    response = put_items(
        client,
        headers,
        itinerary["id"],
        [
            item(dests[1], 1, "09:00", "11:00"),  # 10.000-15.000 -> 12.500
            item(dests[2], 1, "11:00", "12:30", est_cost=50_000, note="makan siang"),
            item(dests[0], 2),  # gratis, tanpa jam
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [(i["day_no"], i["est_cost"]) for i in body["items"]] == [(1, 12_500), (1, 50_000), (2, 0)]
    assert body["items"][0]["date"] == itinerary["start_date"]
    assert body["items"][0]["start_time"] == "09:00:00"
    assert body["items"][1]["note"] == "makan siang"
    assert body["items"][0]["destination"]["slug"] == "wisata-01"
    assert body["estimated_budget"] == (12_500 + 50_000) * 2
    assert body["item_count"] == 3

    # Kirim ulang = ganti seluruhnya
    response = put_items(client, headers, itinerary["id"], [item(dests[0], 1)])
    assert len(response.json()["items"]) == 1 and response.json()["estimated_budget"] == 0
    response = put_items(client, headers, itinerary["id"], [])
    assert response.json()["items"] == []


def test_items_keep_submitted_order_per_day(client, db_session):
    dests = seed_destinations(db_session)
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers, days=2)
    body = put_items(
        client, headers, itinerary["id"], [item(dests[3], 2), item(dests[1], 1), item(dests[2], 1)]
    ).json()
    assert [i["destination"]["slug"] for i in body["items"]] == ["wisata-01", "wisata-02", "wisata-03"]


def test_item_validation_reports_each_item(client, db_session):
    dests = seed_destinations(db_session)
    draft = next(d for d in dests if d.status == DataStatus.DRAFT)
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers, days=2)

    response = put_items(
        client,
        headers,
        itinerary["id"],
        [
            item(dests[0], 1, "09:00", "11:00"),
            item(dests[1], 1, "10:30", "12:00"),  # bentrok dengan item 0
            item(dests[2], 3),  # di luar 2 hari
            item(draft, 1),  # belum PUBLISHED
            {"destination_id": str(uuid.uuid4()), "day_no": 1},  # tidak ada
        ],
    )
    assert response.status_code == 422
    details = error_of(response)["details"]
    assert details["items.1.start_time"] == "Bentrok dengan jadwal lain di hari ke-1 (09:00-11:00)"
    assert details["items.2.day_no"] == "Hari ke-3 di luar rentang perjalanan (1-2)"
    assert details["items.3.destination_id"] == "Destinasi tidak ditemukan"
    assert details["items.4.destination_id"] == "Destinasi tidak ditemukan"
    assert "items.0.start_time" not in details
    assert db_session.scalar(select(func.count()).select_from(ItineraryItem)) == 0  # tidak ada yang tersimpan


@pytest.mark.parametrize(
    "extra",
    [
        {"start_time": "09:00"},  # jam selesai kosong
        {"start_time": "11:00", "end_time": "09:00"},  # selesai sebelum mulai
        {"est_cost": -5},
        {"day_no": 0},
    ],
)
def test_item_schema_validation(client, db_session, extra):
    dest = seed_destinations(db_session)[0]
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers)
    response = put_items(client, headers, itinerary["id"], [{**item(dest), **extra}])
    assert response.status_code == 422
    assert any(key.startswith("items.0") for key in error_of(response)["details"])


def test_too_many_items(client, db_session):
    dest = seed_destinations(db_session)[0]
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers)
    response = put_items(client, headers, itinerary["id"], [item(dest)] * (settings.ITINERARY_MAX_ITEMS + 1))
    assert response.status_code == 422


def test_warnings_outside_hours_crowded_and_unavailable(client, db_session):
    dests = seed_destinations(db_session)
    db_session.execute(
        update(Destination).where(Destination.id == dests[0].id).values(open_hours={"setiap_hari": "08:00-17:00"})
    )
    db_session.commit()
    set_crowd(db_session, dests[1], CrowdLevel.RAMAI, 90)
    set_crowd(db_session, dests[2], CrowdLevel.RAMAI, 90, hours_ago=7)  # usang -> tidak diperingatkan
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers)

    body = put_items(
        client,
        headers,
        itinerary["id"],
        [
            item(dests[0], 1, "18:00", "19:00"),
            item(dests[0], 2, "09:00", "10:00"),
            item(dests[1], 1),
            item(dests[2], 2),
        ],
    ).json()
    codes = [[w["code"] for w in i["warnings"]] for i in body["items"]]
    assert codes == [["OUTSIDE_OPEN_HOURS"], ["CROWDED"], [], []]

    # Wisata ditarik setelah masuk jadwal: tetap tampil dengan peringatan, dan jadwal
    # masih bisa disimpan ulang.
    db_session.execute(update(Destination).where(Destination.id == dests[1].id).values(status=DataStatus.DRAFT))
    db_session.commit()
    detail = client.get(f"{URL}/{itinerary['id']}", headers=headers).json()
    assert "UNAVAILABLE" in [w["code"] for w in detail["items"][1]["warnings"]]
    resend = [item(dests[0], 1), item(dests[1], 1)]
    assert put_items(client, headers, itinerary["id"], resend).status_code == 200


# ---------------- Budget ----------------


def test_budget_endpoint(client, db_session):
    dests = seed_destinations(db_session)
    headers = auth_headers(client)
    itinerary = new_itinerary(client, headers, days=3, num_people=2, budget_limit=100_000)
    put_items(
        client,
        headers,
        itinerary["id"],
        [item(dests[1], 1), item(dests[2], 1, est_cost=20_000), item(dests[3], 3, est_cost=7_500)],
    )

    budget = client.get(f"{URL}/{itinerary['id']}/budget", headers=headers).json()
    assert budget["per_person"] == 12_500 + 20_000 + 7_500
    assert budget["total"] == 80_000
    assert budget["status"] == "OK" and budget["remaining"] == 20_000
    assert [(d["day_no"], d["item_count"], d["total"]) for d in budget["days"]] == [
        (1, 2, 65_000),
        (2, 0, 0),
        (3, 1, 15_000),
    ]
    assert budget["days"][2]["date"] == future(9)

    stored = db_session.scalar(select(Itinerary.estimated_budget).where(Itinerary.id == uuid.UUID(itinerary["id"])))
    assert stored == 80_000

    client.patch(f"{URL}/{itinerary['id']}", json={"budget_limit": 50_000}, headers=headers)
    budget = client.get(f"{URL}/{itinerary['id']}/budget", headers=headers).json()
    assert budget["status"] == "OVER" and budget["remaining"] == -30_000
