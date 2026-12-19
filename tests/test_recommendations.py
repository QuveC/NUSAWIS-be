"""GET /recommendations dan skor rekomendasi (SDD 7.5, 7.6)."""

from collections import Counter

import pytest
from sqlalchemy import update

from app.models.destination import CrowdLevel, Destination
from app.models.user import UserRole
from app.services.recommendation import (
    Candidate,
    Interaction,
    build_profile,
    crowd,
    facility_jaccard,
    final_score,
    global_score,
    personal_score,
    personal_weight,
    popularity,
    rank,
)
from tests.helpers import API, auth_headers, seed_destinations, set_crowd

URL = f"{API}/recommendations"


def cand(i: int, category: int = 1, quality: float = 50, reviews: int = 10, favs: int = 0, level=None, facilities=()):
    return Candidate(
        id=f"d{i:03d}",
        category_id=category,
        facilities=frozenset(facilities),
        quality_score=quality,
        rating_count=reviews,
        crowd_level=level,
        favorite_count=favs,
    )


# ---------------- Komponen (fungsi murni) ----------------


def test_components():
    assert popularity(0, 0) == 0
    assert popularity(3, 3) == 1
    assert 0 < popularity(1, 10) < popularity(5, 10) < 1
    assert crowd(cand(1, level="SEPI")) == 1
    assert crowd(cand(1, level="RAMAI")) == 0.2
    assert crowd(cand(1)) == 0.5  # tidak diketahui
    assert personal_weight(0) == 0
    assert personal_weight(2) == 0.4
    assert personal_weight(9) == 1


def test_weighted_facility_jaccard():
    assert facility_jaccard({"Parkir": 1, "Toilet": 1}, frozenset({"Parkir"})) == 0.5
    assert facility_jaccard({"Parkir": 1, "Toilet": 0.5}, frozenset({"Toilet"})) == 0.25
    assert facility_jaccard({}, frozenset()) == 0


def test_profile_from_favorites_and_good_ratings():
    profile = build_profile(
        [
            Interaction(1, frozenset({"Parkir"}), weight=2),  # favorit
            Interaction(2, frozenset({"Toilet"}), weight=1),  # rating >= 4
            Interaction(3, frozenset({"Gazebo"}), weight=0),  # rating < 4: tidak ikut profil
        ],
        interaction_count=3,
    )
    assert profile.category_weights == {1: 1.0, 2: 0.5}
    assert profile.facility_weights == {"Parkir": 1.0, "Toilet": 0.5}


def test_global_and_personal_formulas():
    c = cand(1, category=1, quality=80, level="SEPI", favs=3, facilities={"Parkir"})
    assert global_score(c, max_favorites=3) == pytest.approx(0.6 * 0.8 + 0.2 * 1 + 0.2 * 1)

    profile = build_profile([Interaction(1, frozenset({"Parkir"}), 2)], interaction_count=1)
    pref = 0.7 * 1 + 0.3 * 1
    assert personal_score(c, profile, 3) == pytest.approx(0.4 * 0.8 + 0.3 * pref + 0.15 * 1 + 0.15 * 1)

    a = 0.2  # n = 1
    expected = a * personal_score(c, profile, 3) + (1 - a) * global_score(c, 3)
    assert final_score(c, profile, 3) == pytest.approx(expected)
    assert final_score(c, None, 3) == global_score(c, 3)


# ---------------- Ranking ----------------


def test_rank_sorted_with_tie_break_quality_then_id():
    # Skor global sama persis: kualitas 50 + tidak diketahui; tie-break id
    result = rank([cand(3), cand(1), cand(2)], None, limit=3)
    assert [r.candidate.id for r in result] == ["d001", "d002", "d003"]
    scores = [r.score for r in rank([cand(i, quality=q) for i, q in enumerate([40, 90, 70])], None, 3)]
    assert scores == sorted(scores, reverse=True)


def test_rank_max_three_per_category_in_top_ten():
    candidates = [cand(i, category=1, quality=99 - i) for i in range(10)]  # kategori 1 paling bagus
    candidates += [cand(100 + i, category=2 + i % 3, quality=50) for i in range(10)]
    top = rank(candidates, None, limit=15)
    assert Counter(r.candidate.category_id for r in top[:10])[1] == 3
    assert len(top) == 15
    assert [r.candidate.category_id for r in top[10:]].count(1) >= 1  # setelah 10 teratas bebas


def test_rank_reserves_one_slot_for_rarely_reviewed():
    candidates = [cand(i, category=i % 5, quality=90, reviews=50) for i in range(12)]
    candidates.append(cand(99, category=0, quality=10, reviews=0))  # skor rendah, ulasan < 3
    top = rank(candidates, None, limit=10)
    assert "d099" in [r.candidate.id for r in top]
    assert top[-1].candidate.id == "d099"  # tetap diurutkan menurut skor


def test_rank_excludes_rated_destinations():
    profile = build_profile([], interaction_count=1, rated_ids={"d001"})
    assert "d001" not in [r.candidate.id for r in rank([cand(1), cand(2)], profile, 10)]


def test_preference_moves_matching_category_up():
    candidates = [cand(1, category=1, quality=60), cand(2, category=2, quality=55)]
    assert rank(candidates, None, 2)[0].candidate.id == "d001"
    profile = build_profile([Interaction(2, frozenset(), 2)] * 5, interaction_count=5)
    assert rank(candidates, profile, 2)[0].candidate.id == "d002"


# ---------------- Endpoint ----------------


def set_quality(db, destination, value):
    db.execute(update(Destination).where(Destination.id == destination.id).values(quality_score=value))
    db.commit()


def test_guest_gets_global_recommendations(client, db_session):
    dests = seed_destinations(db_session)
    set_quality(db_session, dests[20], 95)
    set_crowd(db_session, dests[3], CrowdLevel.SEPI, 1)

    response = client.get(URL)
    assert response.status_code == 200
    body = response.json()
    assert body["meta"] == {"mode": "global", "interactions": 0, "personal_weight": 0, "total": 10}
    assert len(body["data"]) == 10
    assert body["data"][0]["slug"] == "wisata-20"
    slugs = [d["slug"] for d in body["data"]]
    assert "pantai-rahasia" not in slugs  # DRAFT
    assert "wisata-03" in slugs  # keramaian SEPI menaikkan skor
    scores = [d["score"] for d in body["data"]]
    assert scores == sorted(scores, reverse=True)
    first = body["data"][0]
    assert {"id", "name", "category", "district", "crowd", "cover_photo_url", "avg_rating"} <= set(first)

    assert len(client.get(URL, params={"limit": 3}).json()["data"]) == 3
    assert client.get(URL, params={"limit": 0}).status_code == 422
    assert client.get(URL, params={"limit": 21}).status_code == 422


def test_invalid_session_is_treated_as_guest(client, db_session):
    seed_destinations(db_session)
    response = client.get(URL, headers={"Authorization": "Bearer bukan-token"})
    assert response.status_code == 200 and response.json()["meta"]["mode"] == "global"


def test_pengelola_gets_global(client, db_session):
    seed_destinations(db_session)
    headers = auth_headers(client, "pengelola@example.com", role=UserRole.PENGELOLA, db=db_session)
    assert client.get(URL, headers=headers).json()["meta"]["mode"] == "global"


def test_user_gets_personal_recommendations(client, db_session):
    dests = seed_destinations(db_session)
    headers = auth_headers(client)
    assert client.get(URL, headers=headers).json()["meta"]["mode"] == "global"  # belum ada interaksi

    # Favorit 3 warung (kategori 2), rating 1 pantai (kategori 1)
    for d in dests[15:18]:
        assert client.put(f"{API}/me/favorites/{d.id}", headers=headers).status_code == 200
    rated = dests[0]
    client.post(f"{API}/destinations/{rated.id}/ratings", json={"score": 2}, headers=headers)

    # Cache user langsung diperbarui setelah favorit / rating berubah
    body = client.get(URL, headers=headers).json()
    assert body["meta"] == {"mode": "personal", "interactions": 4, "personal_weight": 0.8, "total": 10}
    slugs = [d["slug"] for d in body["data"]]
    assert rated.slug not in slugs  # sudah dirating -> dikeluarkan
    assert body["data"][0]["category"]["id"] == 2
    assert sum(d["category"]["id"] == 2 for d in body["data"]) >= 5

    # Tamu tidak terpengaruh profil user
    guest = client.get(URL).json()
    assert guest["meta"] == {"mode": "global", "interactions": 0, "personal_weight": 0, "total": 10}


def test_profile_and_quality_score_explain_personal_recommendations(client, db_session):
    dests = seed_destinations(db_session)
    budi, sari = auth_headers(client, "budi@example.com"), auth_headers(client, "sari@example.com")
    assert client.get(URL, headers=budi).json()["profile"] == {"favorites": [], "ratings": []}

    client.put(f"{API}/me/favorites/{dests[15].id}", headers=budi)
    client.post(f"{API}/destinations/{dests[0].id}/ratings", json={"score": 5}, headers=budi)
    body = client.get(URL, headers=budi).json()
    assert [f["slug"] for f in body["profile"]["favorites"]] == ["wisata-15"]
    assert body["profile"]["favorites"][0]["category"]["slug"] == "kuliner"
    assert [(r["slug"], r["score"]) for r in body["profile"]["ratings"]] == [("wisata-00", 5)]
    assert all(0 <= d["quality_score"] <= 100 for d in body["data"])

    # Profil hanya milik user itu sendiri: tidak bocor ke user lain, tamu, atau Pengelola
    assert client.get(URL, headers=sari).json()["profile"] == {"favorites": [], "ratings": []}
    assert client.get(URL).json()["profile"] is None
    pengelola = auth_headers(client, "p@example.com", role=UserRole.PENGELOLA, db=db_session)
    assert client.get(URL, headers=pengelola).json()["profile"] is None
