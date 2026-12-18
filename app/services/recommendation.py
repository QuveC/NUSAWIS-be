"""Skor & ranking rekomendasi (SDD 7.5, 7.6). Fungsi murni (ADR-05): tanpa database.

Personal (user yang punya interaksi):
    skor = 0.40 x kualitas + 0.30 x preferensi + 0.15 x keramaian + 0.15 x popularitas
Global (tamu / user tanpa interaksi):
    skor = 0.60 x kualitas + 0.20 x keramaian + 0.20 x popularitas
Interaksi sedikit:
    final = a x personal + (1 - a) x global, a = min(1, n / 5)

Komponen (semua 0-1):
- kualitas    = quality_score / 100 (fuzzy Sugeno, SDD 7.4)
- preferensi  = 0.7 x bobot kategori + 0.3 x Jaccard fasilitas.
                Profil dari favorit (+2) dan rating >= 4 (+1).
- keramaian   = SEPI 1, SEDANG 0.6, RAMAI 0.2, tidak diketahui 0.5
- popularitas = log(1 + jumlah favorit) / log(1 + favorit maksimum)

Ranking: skor menurun, tie-break kualitas lalu id. Wisata yang sudah dirating dikeluarkan.
Di 10 teratas: maksimal 3 wisata per kategori, dan 1 slot untuk wisata dengan ulasan < 3.
Parameter di bawah sama dengan SDD [D-06], ubah di sini kalau tim menyetujui bobot baru.
"""

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

# --- Bobot SDD 7.5 / 7.6 ---
W_QUALITY, W_PREFERENCE, W_CROWD, W_POPULARITY = 0.40, 0.30, 0.15, 0.15
G_QUALITY, G_CROWD, G_POPULARITY = 0.60, 0.20, 0.20
W_CATEGORY, W_FACILITY = 0.7, 0.3
FAVORITE_WEIGHT, GOOD_RATING_WEIGHT = 2, 1
GOOD_RATING = 4  # rating >= 4 ikut membentuk profil
FULL_PERSONAL_AT = 5  # a = min(1, n / 5)

CROWD_SCORE = {"SEPI": 1.0, "SEDANG": 0.6, "RAMAI": 0.2}
CROWD_UNKNOWN = 0.5

TOP_N = 10  # aturan keberagaman berlaku di 10 teratas
MAX_PER_CATEGORY = 3
EXPLORE_SLOTS = 1  # slot untuk wisata baru / jarang diulas
EXPLORE_MAX_REVIEWS = 3  # "ulasan kurang dari 3"


@dataclass(frozen=True)
class Candidate:
    id: str
    category_id: int
    facilities: frozenset[str]
    quality_score: float  # 0-100
    rating_count: int
    crowd_level: str | None  # None = belum ada data / sudah usang
    favorite_count: int


@dataclass(frozen=True)
class Interaction:
    """Wisata yang pernah difavoritkan atau dirating user."""

    category_id: int
    facilities: frozenset[str]
    weight: int  # favorit +2, rating >= 4 +1, rating < 4 = 0


@dataclass
class Profile:
    category_weights: dict[int, float] = field(default_factory=dict)  # 0-1
    facility_weights: dict[str, float] = field(default_factory=dict)  # 0-1
    interactions: int = 0  # n untuk a = min(1, n/5)
    rated_ids: frozenset[str] = frozenset()  # dikeluarkan dari rekomendasi


def _normalize(weights: Counter) -> dict:
    top = max(weights.values(), default=0)
    return {key: value / top for key, value in weights.items()} if top > 0 else {}


def build_profile(
    interactions: Iterable[Interaction], *, interaction_count: int, rated_ids: Iterable[str] = ()
) -> Profile:
    """Bobot kategori & fasilitas dari favorit (+2) dan rating >= 4 (+1), dinormalisasi ke 0-1."""
    categories: Counter = Counter()
    facilities: Counter = Counter()
    for item in interactions:
        if item.weight <= 0:
            continue
        categories[item.category_id] += item.weight
        for facility in item.facilities:
            facilities[facility] += item.weight
    return Profile(
        category_weights=_normalize(categories),
        facility_weights=_normalize(facilities),
        interactions=interaction_count,
        rated_ids=frozenset(rated_ids),
    )


# ---------------- Komponen ----------------


def quality(candidate: Candidate) -> float:
    return min(max(candidate.quality_score / 100, 0.0), 1.0)


def crowd(candidate: Candidate) -> float:
    return CROWD_SCORE.get(candidate.crowd_level or "", CROWD_UNKNOWN)


def popularity(favorite_count: int, max_favorites: int) -> float:
    if max_favorites <= 0:
        return 0.0
    return math.log1p(favorite_count) / math.log1p(max_favorites)


def facility_jaccard(profile_weights: dict[str, float], facilities: frozenset[str]) -> float:
    """Jaccard berbobot: jumlah min / jumlah max. Kalau semua bobot 1 = Jaccard biasa."""
    keys = set(profile_weights) | set(facilities)
    if not keys:
        return 0.0
    top = sum(max(profile_weights.get(k, 0.0), 1.0 if k in facilities else 0.0) for k in keys)
    low = sum(min(profile_weights.get(k, 0.0), 1.0 if k in facilities else 0.0) for k in keys)
    return low / top if top > 0 else 0.0


def preference(candidate: Candidate, profile: Profile) -> float:
    category = profile.category_weights.get(candidate.category_id, 0.0)
    return W_CATEGORY * category + W_FACILITY * facility_jaccard(
        profile.facility_weights, candidate.facilities
    )


def global_score(candidate: Candidate, max_favorites: int) -> float:
    return (
        G_QUALITY * quality(candidate)
        + G_CROWD * crowd(candidate)
        + G_POPULARITY * popularity(candidate.favorite_count, max_favorites)
    )


def personal_score(candidate: Candidate, profile: Profile, max_favorites: int) -> float:
    return (
        W_QUALITY * quality(candidate)
        + W_PREFERENCE * preference(candidate, profile)
        + W_CROWD * crowd(candidate)
        + W_POPULARITY * popularity(candidate.favorite_count, max_favorites)
    )


def personal_weight(interactions: int) -> float:
    """a = min(1, n / 5)."""
    return min(1.0, max(interactions, 0) / FULL_PERSONAL_AT)


def final_score(candidate: Candidate, profile: Profile | None, max_favorites: int) -> float:
    base = global_score(candidate, max_favorites)
    if profile is None or profile.interactions <= 0:
        return base
    a = personal_weight(profile.interactions)
    return a * personal_score(candidate, profile, max_favorites) + (1 - a) * base


# ---------------- Ranking ----------------


@dataclass(frozen=True)
class Ranked:
    candidate: Candidate
    score: float


def _is_explore(candidate: Candidate) -> bool:
    return candidate.rating_count < EXPLORE_MAX_REVIEWS


def rank(candidates: Sequence[Candidate], profile: Profile | None, limit: int) -> list[Ranked]:
    """Urutan rekomendasi sesuai SDD 7.5 & 7.6."""
    excluded = profile.rated_ids if profile else frozenset()
    pool = [c for c in candidates if c.id not in excluded]
    max_favorites = max((c.favorite_count for c in pool), default=0)
    scored = sorted(
        (Ranked(c, final_score(c, profile, max_favorites)) for c in pool),
        key=lambda r: (-r.score, -r.candidate.quality_score, r.candidate.id),
    )

    top_n = min(TOP_N, limit, len(scored))
    chosen: list[Ranked] = []
    chosen_ids: set[str] = set()
    per_category: Counter = Counter()

    def take(item: Ranked) -> None:
        chosen.append(item)
        chosen_ids.add(item.candidate.id)
        per_category[item.candidate.category_id] += 1

    def fits(item: Ranked) -> bool:
        return item.candidate.id not in chosen_ids and per_category[item.candidate.category_id] < MAX_PER_CATEGORY

    # 1. Isi 10 teratas dengan batas 3 per kategori, sisakan slot eksplorasi.
    reserve = EXPLORE_SLOTS if any(_is_explore(r.candidate) for r in scored) else 0
    for item in scored:
        if len(chosen) >= top_n - reserve:
            break
        if fits(item):
            take(item)

    # 2. Slot eksplorasi: wisata dengan ulasan < 3 terbaik, kalau belum ada di daftar.
    if reserve and not any(_is_explore(r.candidate) for r in chosen):
        explore = next((r for r in scored if _is_explore(r.candidate) and fits(r)), None)
        explore = explore or next((r for r in scored if _is_explore(r.candidate) and r.candidate.id not in chosen_ids), None)
        if explore is not None and len(chosen) < top_n:
            take(explore)

    # 3. Sisa slot 10 teratas: batas kategori dulu, lalu dilonggarkan kalau kategorinya sedikit.
    for respect_cap in (True, False):
        for item in scored:
            if len(chosen) >= top_n:
                break
            if item.candidate.id in chosen_ids:
                continue
            if respect_cap and not fits(item):
                continue
            take(item)

    # 10 teratas tetap ditampilkan urut skor menurun.
    head = sorted(chosen, key=lambda r: (-r.score, -r.candidate.quality_score, r.candidate.id))

    # 4. Setelah 10 teratas: urut skor biasa.
    tail = [r for r in scored if r.candidate.id not in chosen_ids][: max(limit - len(head), 0)]
    return head + tail
