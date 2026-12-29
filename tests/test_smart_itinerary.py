"""Itinerary cerdas: dibuat otomatis dari budget + rekomendasi, acak ulang, ganti satu jadwal."""

import random
import time as timer
import uuid
from dataclasses import replace
from datetime import date, time, timedelta

import pytest
from sqlalchemy import select, update

from app.models.destination import Category, DataStatus, Destination
from app.models.itinerary import ItineraryItem
from app.models.user import UserRole
from app.services.itinerary_planner import (
    PlanCandidate,
    PlannedStop,
    PlanRequest,
    date_range,
    plan_itinerary,
    reroll_stop,
)
from app.services.itinerary_service import local_today
from tests.helpers import API, auth_headers, error_of, seed_destinations

URL = f"{API}/itineraries"
MONDAY = date(2026, 12, 21)
SLUGS = {1: "objek-wisata", 2: "kuliner", 3: "akomodasi", 4: "kegiatan-wisata"}


def cand(i, category=1, cost=10_000, score=0.5, district=1, hours=None, **extra) -> PlanCandidate:
    return PlanCandidate(
        id=f"d{i:03d}", name=f"Wisata {i}", category_id=category, category_slug=SLUGS[category],
        district_id=district, cost=cost, open_hours=hours, score=score, **extra,
    )  # fmt: skip


def pool(n=40, seed=0) -> list[PlanCandidate]:
    rng = random.Random(seed)
    return [
        cand(i, category=rng.choice([1, 1, 2, 4]), cost=rng.choice([0, 5_000, 15_000, 40_000]),
             score=rng.random(), district=rng.choice([1, 2, 3]))
        for i in range(n)
    ]  # fmt: skip


def request(days=2, pace=3, budget=None, **extra) -> PlanRequest:
    return PlanRequest(dates=date_range(MONDAY, MONDAY + timedelta(days=days - 1)), stops_per_day=pace,
                       budget_per_person=budget, **extra)  # fmt: skip


def minutes(t: time) -> int:
    return t.hour * 60 + t.minute


# ---------------- Penyusun (fungsi murni) ----------------


@pytest.mark.parametrize("seed", range(15))
def test_budget_is_never_exceeded(seed):
    result = plan_itinerary(pool(seed=seed), request(days=3, pace=4, budget=60_000, seed=seed))
    assert sum(s.cost for s in result.stops) <= 60_000
    assert len({s.destination_id for s in result.stops}) == len(result.stops)  # tanpa duplikat


def test_zero_budget_uses_only_free_places_and_explains():
    candidates = [cand(i, cost=0 if i < 3 else 20_000) for i in range(10)]
    result = plan_itinerary(candidates, request(days=2, pace=3, budget=0, seed=1))
    assert {s.cost for s in result.stops} == {0} and len(result.stops) == 3
    assert result.notes == ["Hanya 3 dari 6 jadwal terisi: budget 0, jadi hanya wisata gratis yang dipakai."]


def test_pace_lunch_and_schedule_shape():
    result = plan_itinerary(pool(), request(days=2, pace=4, seed=3))
    assert len(result.stops) == 8
    by_id = {c.id: c for c in pool()}
    for day_no in (1, 2):
        day = sorted((s for s in result.stops if s.day_no == day_no), key=lambda s: s.start)
        assert minutes(day[0].start) == 8 * 60
        for a, b in zip(day, day[1:]):
            assert minutes(a.end) + 30 <= minutes(b.start)  # jeda perjalanan, tidak bentrok
        foods = [s for s in day if by_id[s.destination_id].category_slug == "kuliner"]
        assert len(foods) == 1 and 11 * 60 <= minutes(foods[0].start) <= 14 * 60  # makan siang
        assert foods[0].reason.startswith("Makan siang")
    assert plan_itinerary(pool(), request(days=1, pace=2, seed=3)).stops.__len__() == 2


def test_not_visitable_categories_skipped_unless_chosen():
    candidates = [cand(i, category=3, score=0.99) for i in range(5)] + [cand(10 + i, score=0.1) for i in range(5)]
    picked = plan_itinerary(candidates, request(days=1, pace=2, seed=1)).stops
    assert all(s.destination_id.startswith("d01") for s in picked)  # akomodasi tidak dipakai
    chosen = plan_itinerary(candidates, request(days=1, pace=2, seed=1, preferred_categories=frozenset({3}))).stops
    assert all(s.destination_id.startswith("d00") for s in chosen)


def test_penginapan_slug_is_not_a_visit():
    stay = [replace(cand(i, score=0.99), category_slug="penginapan", category_id=9) for i in range(5)]
    stops = plan_itinerary(stay + [cand(10 + i, score=0.1) for i in range(5)], request(days=1, pace=2, seed=1)).stops
    assert len(stops) == 2 and all(s.destination_id.startswith("d01") for s in stops)


def test_preferred_category_wins_over_slightly_better_score():
    candidates = [cand(i, category=1, score=0.6) for i in range(6)] + [cand(20 + i, category=4, score=0.5) for i in range(6)]
    result = plan_itinerary(candidates, request(days=1, pace=2, seed=2, preferred_categories=frozenset({4})))
    assert all(s.destination_id.startswith("d02") for s in result.stops)


def test_opening_hours_are_respected():
    candidates = [
        cand(1, score=0.9, hours={"setiap_hari": "10:00-15:00"}),
        cand(2, score=0.8, hours={"setiap_hari": "08:00-17:00", "senin": "tutup"}),  # MONDAY tutup
        cand(3, score=0.1),
    ]
    stops = plan_itinerary(candidates, request(days=1, pace=2, seed=1)).stops
    by_id = {s.destination_id: s for s in stops}
    assert "d002" not in by_id
    assert minutes(by_id["d001"].start) >= 10 * 60 and minutes(by_id["d001"].end) <= 15 * 60


def test_same_seed_same_plan_and_rerolls_differ():
    first = plan_itinerary(pool(60), request(days=2, pace=3, seed=11)).stops
    assert first == plan_itinerary(pool(60), request(days=2, pace=3, seed=11)).stops
    others = {tuple(s.destination_id for s in plan_itinerary(pool(60), request(days=2, pace=3, seed=s)).stops) for s in range(8)}
    assert len(others) > 1  # acak ulang memberi variasi


def test_avoid_previous_results_when_possible():
    first = plan_itinerary(pool(60), request(days=1, pace=3, seed=4)).stops
    shown = frozenset(s.destination_id for s in first)
    again = plan_itinerary(pool(60), request(days=1, pace=3, seed=4, avoid=shown)).stops
    assert not shown & {s.destination_id for s in again}


def test_fixed_stops_count_and_do_not_overlap():
    fixed = [PlannedStop("d000", 1, time(8, 0), time(10, 0), 30_000)]
    result = plan_itinerary(pool(), request(days=1, pace=3, budget=50_000, seed=5, fixed=fixed))
    assert len(result.stops) == 2 and "d000" not in {s.destination_id for s in result.stops}
    assert all(minutes(s.start) >= 10 * 60 + 30 for s in result.stops)
    assert 30_000 + sum(s.cost for s in result.stops) <= 50_000


def test_fills_the_day_around_a_kept_afternoon_stop():
    # Regresi (ditemukan saat uji di browser): stop manual 15:00-16:00 membuat jadwal baru baru
    # dimulai 16:30 dan "makan siang" jatuh sore hari. Sekarang pagi diisi dulu.
    fixed = [PlannedStop("d000", 1, time(15, 0), time(16, 0), 0)]
    stops = plan_itinerary(pool(), request(days=1, pace=3, seed=7, fixed=fixed)).stops
    assert len(stops) == 2 and min(minutes(s.start) for s in stops) == 8 * 60
    for s in stops:  # tidak bentrok dengan stop manual (termasuk jeda 30 menit)
        assert minutes(s.end) + 30 <= 15 * 60 or minutes(s.start) >= 16 * 60 + 30
    lunch = [s for s in stops if s.reason.startswith("Makan siang")]
    assert all(11 * 60 <= minutes(s.start) <= 14 * 60 for s in lunch)


def test_no_late_lunch():
    fixed = [PlannedStop("d000", 1, time(8, 0), time(15, 0), 0)]  # pagi-siang sudah penuh
    stops = plan_itinerary(pool(), request(days=1, pace=3, seed=1, fixed=fixed)).stops
    assert stops and not any(s.reason.startswith("Makan siang") for s in stops)


def test_reroll_stop_keeps_slot_and_budget():
    candidates = pool(60)
    stops = plan_itinerary(candidates, request(days=1, pace=3, budget=100_000, seed=6)).stops
    target, others = stops[0], stops[1:]
    exclude = {s.destination_id for s in stops}
    new = reroll_stop(candidates, request(days=1, pace=3, budget=100_000, seed=9), target=target, day=MONDAY,
                      other_stops=others, exclude=exclude)  # fmt: skip
    assert new.destination_id not in exclude and new.start == target.start
    assert minutes(new.end) + 30 <= minutes(others[0].start)
    assert new.cost + sum(s.cost for s in others) <= 100_000
    assert reroll_stop(candidates, request(budget=100_000), target=target, day=MONDAY, other_stops=others,
                       exclude={c.id for c in candidates}) is None  # fmt: skip


def test_planner_is_fast_for_10k_destinations():
    started = timer.perf_counter()
    result = plan_itinerary(pool(10_000), request(days=7, pace=4, budget=500_000, seed=1))
    assert len(result.stops) == 28 and timer.perf_counter() - started < 3


# ---------------- Endpoint ----------------


def future(days=7) -> str:
    return (local_today() + timedelta(days=days)).isoformat()


def generate(client, headers, **body):
    payload = {"start_date": future(7), "end_date": future(8), "num_people": 2, "budget_limit": 100_000, "seed": 1} | body
    return client.post(f"{URL}/generate", json=payload, headers=headers)


@pytest.fixture()
def user(client, db_session):
    seed_destinations(db_session)
    return auth_headers(client)


def test_generate_requires_user(client, db_session):
    seed_destinations(db_session)
    assert generate(client, {}).status_code == 401
    pengelola = auth_headers(client, "p@example.com", role=UserRole.PENGELOLA, db=db_session)
    assert generate(client, pengelola).status_code == 403


def test_generate_itinerary(client, db_session, user):
    response = generate(client, user, pace="SEDANG")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["title"] == "Liburan 2 hari" and body["num_people"] == 2
    assert body["preferences"] == {"pace": "SEDANG", "category_ids": [], "district_ids": []}
    assert len(body["items"]) == 6
    assert all(i["source"] == "AUTO" and i["reason"] for i in body["items"])
    assert body["estimated_budget"] <= 100_000 and body["budget_status"] == "OK"
    assert body["estimated_budget"] == 2 * sum(i["est_cost"] for i in body["items"])
    slugs = [i["destination"]["slug"] for i in body["items"]]
    assert "pantai-rahasia" not in slugs and len(set(slugs)) == 6  # hanya PUBLISHED, tanpa duplikat
    assert [i["day_no"] for i in body["items"]] == sorted(i["day_no"] for i in body["items"])
    # Tersimpan seperti itinerary biasa
    assert client.get(f"{URL}/{body['id']}", headers=user).json()["items"] == body["items"]


def test_generate_follows_liked_categories(client, db_session, user):
    body = generate(client, user, pace="SANTAI", category_ids=[2], budget_limit=1_000_000).json()
    assert {i["destination"]["category"]["id"] for i in body["items"]} == {2}
    assert all("favoritmu" in i["reason"] for i in body["items"])


def test_generate_uses_favorites_without_explicit_preference(client, db_session, user):
    dests = db_session.scalars(select(Destination).where(Destination.category_id == 2)).all()
    for d in dests[:3]:
        client.put(f"{API}/me/favorites/{d.id}", headers=user)
    body = generate(client, user, pace="SANTAI", budget_limit=1_000_000, end_date=future(7)).json()
    assert all(i["destination"]["category"]["id"] == 2 for i in body["items"])


def test_generate_small_budget(client, db_session, user):
    body = generate(client, user, budget_limit=0).json()
    assert all(i["est_cost"] == 0 for i in body["items"])
    assert body["estimated_budget"] == 0
    tiny = generate(client, user, budget_limit=0, num_people=1, end_date=future(13), pace="PADAT").json()
    assert tiny["notes"] and "jadwal terisi" in tiny["notes"][0]


@pytest.mark.parametrize(
    "body, field",
    [
        ({"start_date": (date.today() - timedelta(days=3)).isoformat()}, "start_date"),
        ({"category_ids": [99]}, "category_ids"),
        ({"district_ids": [99]}, "district_ids"),
        ({"budget_limit": None}, "budget_limit"),
        ({"pace": "NGEBUT"}, "pace"),
        ({"end_date": "2000-01-01"}, "end_date"),
    ],
)
def test_generate_validation(client, user, body, field):
    response = generate(client, user, **body)
    assert response.status_code == 422
    assert field in error_of(response)["details"]


def test_regenerate_keeps_manual_and_changes_auto(client, db_session, user):
    body = generate(client, user, pace="SANTAI", budget_limit=1_000_000).json()
    iid = body["id"]
    auto_ids = {i["destination"]["id"] for i in body["items"]}
    manual = db_session.scalar(select(Destination).where(Destination.slug == "wisata-24"))
    items = [
        {k: i[k] for k in ("day_no", "start_time", "end_time", "est_cost", "source", "reason")}
        | {"destination_id": i["destination"]["id"]}
        for i in body["items"]
    ] + [{"destination_id": str(manual.id), "day_no": 1, "start_time": "17:00", "end_time": "18:00"}]
    assert client.patch(f"{URL}/{iid}/items", json={"items": items}, headers=user).status_code == 200

    again = client.post(f"{URL}/{iid}/regenerate", json={"seed": 2}, headers=user).json()
    sources = {i["destination"]["slug"]: i["source"] for i in again["items"]}
    assert sources["wisata-24"] == "MANUAL"  # manual dipertahankan
    new_auto = {i["destination"]["id"] for i in again["items"] if i["source"] == "AUTO"}
    assert new_auto and not new_auto & auto_ids  # susunan AUTO benar-benar baru

    changed = client.post(f"{URL}/{iid}/regenerate", json={"category_ids": [2], "seed": 3}, headers=user).json()
    assert changed["preferences"]["category_ids"] == [2]
    assert {i["destination"]["category"]["id"] for i in changed["items"] if i["source"] == "AUTO"} == {2}


def test_regenerate_keep_item_ids(client, db_session, user):
    body = generate(client, user, budget_limit=1_000_000).json()
    keep = body["items"][0]
    again = client.post(f"{URL}/{body['id']}/regenerate", json={"keep_item_ids": [keep["id"]], "seed": 5}, headers=user).json()
    assert keep["destination"]["id"] in {i["destination"]["id"] for i in again["items"]}
    bad = client.post(f"{URL}/{body['id']}/regenerate", json={"keep_item_ids": [str(uuid.uuid4())]}, headers=user)
    assert bad.status_code == 422


def test_reroll_single_item(client, db_session, user):
    body = generate(client, user, budget_limit=1_000_000).json()
    target = body["items"][0]
    result = client.post(f"{URL}/{body['id']}/items/{target['id']}/reroll", json={"seed": 4}, headers=user)
    assert result.status_code == 200, result.text
    after = {i["id"]: i for i in result.json()["items"]}[target["id"]]
    assert after["destination"]["id"] != target["destination"]["id"]
    assert after["start_time"] == target["start_time"] and after["source"] == "AUTO"
    others = [i["destination"]["id"] for i in result.json()["items"] if i["id"] != target["id"]]
    assert after["destination"]["id"] not in others
    assert client.post(f"{URL}/{body['id']}/items/{target['id']}/reroll", headers=user).status_code == 200  # tanpa body

    assert client.post(f"{URL}/{body['id']}/items/{uuid.uuid4()}/reroll", headers=user).status_code == 404
    other = auth_headers(client, "other@example.com")
    assert client.post(f"{URL}/{body['id']}/items/{target['id']}/reroll", headers=other).status_code == 404


def test_reroll_without_alternative_is_409(client, db_session, user):
    body = generate(client, user, budget_limit=1_000_000, pace="SANTAI", end_date=future(7)).json()
    keep = {uuid.UUID(i["destination"]["id"]) for i in body["items"]}
    db_session.execute(update(Destination).where(Destination.id.not_in(keep)).values(status=DataStatus.DRAFT))
    db_session.commit()
    response = client.post(f"{URL}/{body['id']}/items/{body['items'][0]['id']}/reroll", headers=user)
    assert response.status_code == 409


def test_put_saves_header_and_items_atomically(client, db_session, user):
    body = generate(client, user, budget_limit=1_000_000).json()
    iid = body["id"]
    first = body["items"][0]
    save = {
        "title": "Trip Bali",
        "start_date": future(10),
        "end_date": future(10),
        "num_people": 3,
        "budget_limit": 500_000,
        "items": [{"destination_id": first["destination"]["id"], "day_no": 1, "start_time": "09:00",
                   "end_time": "10:00", "est_cost": 20_000, "source": "AUTO", "reason": first["reason"]}],
    }  # fmt: skip
    saved = client.put(f"{URL}/{iid}", json=save, headers=user)
    assert saved.status_code == 200, saved.text
    out = saved.json()
    assert (out["title"], out["num_days"], out["num_people"], out["estimated_budget"]) == ("Trip Bali", 1, 3, 60_000)
    assert out["items"][0]["source"] == "AUTO" and out["items"][0]["reason"] == first["reason"]

    # Satu item salah -> judul juga tidak berubah
    broken = save | {"title": "Tidak tersimpan", "items": save["items"] + [{"destination_id": str(uuid.uuid4()), "day_no": 1}]}
    assert client.put(f"{URL}/{iid}", json=broken, headers=user).status_code == 422
    assert client.get(f"{URL}/{iid}", headers=user).json()["title"] == "Trip Bali"
    db_session.expire_all()
    assert len(db_session.scalars(select(ItineraryItem)).all()) == 1


def test_category_slug_contract(db_session):
    # Penyusun mengenali kuliner & kategori bukan-kunjungan dari slug kategori.
    seed_destinations(db_session)
    assert {c.slug for c in db_session.scalars(select(Category))} >= {"kuliner", "akomodasi"}
