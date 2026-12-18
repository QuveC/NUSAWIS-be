"""GET /destinations (cari, filter, urut, kelompok, halaman) dan GET /destinations/:slug."""

from sqlalchemy import update

from app.core.cache import invalidate_namespace
from app.core.redis import set_redis_client
from app.models.destination import CrowdLevel, Destination
from app.services.destination_service import SEARCH_CACHE_NAMESPACE, normalize_query
from tests.helpers import API, N_PUBLISHED, PHOTO_COVER, PHOTO_SECOND, error_of, seed_destinations, set_crowd

URL = f"{API}/destinations"


def get_list(client, **params):
    r = client.get(URL, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def slugs(body):
    return [item["slug"] for item in body["data"]]


# ---------------- Format & halaman (SDD 8.1, 7.2) ----------------


def test_list_format_and_pagination_without_login(client, db_session):
    seed_destinations(db_session)

    first = get_list(client)
    assert set(first) == {"data", "meta"}
    assert first["meta"] == {"page": 1, "per_page": 20, "total": N_PUBLISHED}
    assert len(first["data"]) == 20

    second = get_list(client, page=2)  # tamu boleh pindah halaman (SDD bab 2)
    assert second["meta"] == {"page": 2, "per_page": 20, "total": N_PUBLISHED}
    assert len(second["data"]) == N_PUBLISHED - 20
    assert not set(slugs(first)) & set(slugs(second))

    beyond = get_list(client, page=99)
    assert beyond["data"] == [] and beyond["meta"]["total"] == N_PUBLISHED

    item = first["data"][0]
    assert set(item) == {
        "id", "name", "slug", "address", "category", "district", "price_min", "price_max",
        "avg_rating", "rating_count", "cover_photo_url", "crowd",
    }
    assert "pantai-rahasia" not in slugs(first) + slugs(second)  # DRAFT tidak terlihat


def test_per_page_limit(client, db_session):
    seed_destinations(db_session)
    assert get_list(client, per_page=50)["meta"]["per_page"] == 50
    r = client.get(URL, params={"per_page": 51})
    assert r.status_code == 422
    error = error_of(r)
    assert error["code"] == "VALIDATION_FAILED" and "per_page" in error["details"]


# ---------------- Urutan & kelompok (SDD 7.2) ----------------


def test_sort_options(client, db_session):
    dests = seed_destinations(db_session)
    published = [d for d in dests if d.slug != "pantai-rahasia"]
    params = {"per_page": 50}

    names = [i["name"] for i in get_list(client, **params)["data"]]
    assert names == sorted(names)  # default tanpa q: nama

    prices = [i["price_min"] for i in get_list(client, sort="price_asc", **params)["data"]]
    known = [p for p in prices if p is not None]
    assert known == sorted(known) and prices[-1] is None  # harga kosong di akhir

    prices = [i["price_min"] for i in get_list(client, sort="price_desc", **params)["data"]]
    known = [p for p in prices if p is not None]
    assert known == sorted(known, reverse=True) and prices[-1] is None

    ratings = [i["avg_rating"] for i in get_list(client, sort="rating", **params)["data"]]
    assert ratings == sorted(ratings, reverse=True)

    expected = [d.slug for d in sorted(published, key=lambda d: (-d.updated_at.timestamp(), str(d.id)))]
    assert slugs(get_list(client, sort="updated", **params))[:5] == expected[:5]

    r = client.get(URL, params={"sort": "acak"})
    assert r.status_code == 422 and "sort" in error_of(r)["details"]


def test_group_by_category_and_district(client, db_session):
    seed_destinations(db_session)
    data = get_list(client, group_by="category", per_page=50)["data"]
    categories = [i["category"]["name"] for i in data]
    assert categories == sorted(categories)  # Kuliner dulu, lalu Objek Wisata
    in_group = [i["name"] for i in data if i["category"]["name"] == "Kuliner"]
    assert in_group == sorted(in_group)  # di dalam kelompok tetap urut sesuai sort

    districts = [i["district"]["name"] for i in get_list(client, group_by="district", per_page=50)["data"]]
    assert districts == sorted(districts)


# ---------------- Filter (SDD 7.2) ----------------


def test_filters(client, db_session):
    dests = seed_destinations(db_session)
    published = [d for d in dests if d.slug != "pantai-rahasia"]

    def expect(predicate):
        return sorted(d.slug for d in published if predicate(d))

    def result(**params):
        return sorted(slugs(get_list(client, per_page=50, **params)))

    assert result(category_id=2) == expect(lambda d: d.category_id == 2)
    assert result(district_id=1) == expect(lambda d: d.district_id == 1)
    assert result(max_price=0) == expect(lambda d: d.price_min == 0)  # gratis
    assert result(max_price=20_000) == expect(lambda d: d.price_min is not None and d.price_min <= 20_000)
    assert result(min_rating=4) == expect(lambda d: d.avg_rating >= 4)
    assert result(facilities=["Parkir", "Toilet"]) == expect(lambda d: "Toilet" in d.facilities)
    assert result(facilities="Toilet,Parkir") == expect(lambda d: "Toilet" in d.facilities)
    assert result(facilities="Kolam Renang") == []


def test_crowd_filter_uses_only_fresh_data(client, db_session):
    dests = seed_destinations(db_session)
    set_crowd(db_session, dests[0], CrowdLevel.RAMAI, 90)
    set_crowd(db_session, dests[1], CrowdLevel.SEPI, 10)
    set_crowd(db_session, dests[2], CrowdLevel.SEPI, 5, hours_ago=7)  # > 6 jam: belum diperbarui

    assert slugs(get_list(client, crowd_level="RAMAI")) == [dests[0].slug]
    assert slugs(get_list(client, crowd_level="sepi")) == [dests[1].slug]
    assert sorted(slugs(get_list(client, crowd_level="SEPI,RAMAI"))) == sorted([dests[0].slug, dests[1].slug])

    r = client.get(URL, params={"crowd_level": "PENUH"})
    assert r.status_code == 422 and "crowd_level" in error_of(r)["details"]

    stale = get_list(client, q="Wisata 02")["data"][0]["crowd"]
    assert stale["level"] is None and stale["updated_at"] is not None


# ---------------- Pencarian (SDD 7.1) ----------------


def test_search_is_normalized_and_relevance_sorted(client, db_session):
    seed_destinations(db_session)
    body = get_list(client, q="  PANTAI   batu ")
    assert slugs(body) == ["wisata-00"] and body["meta"]["total"] == 1

    # Kata di deskripsi juga dicari.
    assert slugs(get_list(client, q="selancar")) == ["wisata-00"]

    # Kata kunci lebih dari 100 karakter dipotong, bukan ditolak. (Jumlah hasilnya tidak
    # dicek: di PostgreSQL fallback pg_trgm bisa menemukan nama yang mirip.)
    long_query = "pantai " + "x" * 200
    assert client.get(f"{API}/destinations", params={"q": long_query}).status_code == 200
    assert normalize_query(long_query) == ("pantai " + "x" * 200)[:100]
    assert get_list(client, q="   ")["meta"]["total"] == N_PUBLISHED  # kosong = tanpa pencarian


def test_search_results_cached_for_5_minutes(client, db_session, redis_client):
    dests = seed_destinations(db_session)
    before = get_list(client, q="selancar")
    db_session.execute(update(Destination).where(Destination.id == dests[0].id).values(name="Ganti Nama"))
    db_session.commit()
    assert get_list(client, q="selancar") == before  # masih dari cache

    keys = [k for k in redis_client.keys("cache:search:*") if ":lock:" not in k]
    assert keys and 270 <= redis_client.ttl(keys[0]) <= 330  # 5 menit (+- 10%)

    invalidate_namespace(SEARCH_CACHE_NAMESPACE)
    assert get_list(client, q="selancar")["data"][0]["name"] == "Ganti Nama"


def test_list_still_works_when_redis_down(client, db_session):
    seed_destinations(db_session)

    class BrokenRedis:
        def __getattr__(self, _):
            import redis

            def fail(*args, **kwargs):
                raise redis.ConnectionError("mati")

            return fail

    set_redis_client(BrokenRedis())
    assert get_list(client)["meta"]["total"] == N_PUBLISHED


# ---------------- Detail ----------------


def test_detail_by_slug(client, db_session):
    dests = seed_destinations(db_session)
    set_crowd(db_session, dests[0], CrowdLevel.SEDANG, 55)

    r = client.get(f"{URL}/wisata-00")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Pantai Batu Bolong"
    assert [p["url"] for p in body["photos"]] == [PHOTO_COVER, PHOTO_SECOND]
    assert body["crowd"]["level"] == "SEDANG" and body["crowd"]["current_visitors"] == 55
    assert body["quality_score"] == 50  # default: belum ada rating
    assert body["category"]["slug"] == "objek-wisata"

    assert body["photos"][0]["caption"] == "Senja" and body["photos"][1]["caption"] is None

    card = get_list(client, q="batu bolong")["data"][0]
    assert card["cover_photo_url"] == PHOTO_COVER  # foto pertama = sampul
    assert "photos" not in card  # galeri hanya di detail

    # Wisata tanpa foto: sampul null, galeri kosong.
    assert client.get(f"{URL}/wisata-01").json()["photos"] == []
    other = next(d for d in get_list(client, per_page=50)["data"] if d["slug"] == "wisata-01")
    assert other["cover_photo_url"] is None


def test_detail_not_found(client, db_session):
    seed_destinations(db_session)
    for slug in ("pantai-rahasia", "tidak-ada"):  # DRAFT dan tidak ada sama-sama 404
        r = client.get(f"{URL}/{slug}")
        assert r.status_code == 404
        assert error_of(r) == {"code": "NOT_FOUND", "message": "Destinasi tidak ditemukan", "details": {}}
