"""Itinerary otomatis (itinerary cerdas). Fungsi murni (ADR-05): tanpa database.

Masukan: kandidat wisata yang sudah diberi skor oleh sistem rekomendasi (SDD 7.5: kualitas,
preferensi dari favorit/rating, keramaian, popularitas), budget, tanggal, jumlah orang,
kecepatan perjalanan (pace), dan kategori/kecamatan yang disukai.

Cara menyusun:
1. Skor rekomendasi ditambah bonus kategori/kecamatan yang dipilih user. Kategori yang bukan
   tempat dikunjungi (akomodasi, transportasi, jasa pemandu) tidak dipakai kecuali dipilih.
2. Tiap hari diisi `pace` jadwal (SANTAI 2, SEDANG 3, PADAT 4). Hari dengan 3+ jadwal mendapat
   satu tempat kuliner untuk makan siang; kuliner di jam lain hanya untuk user yang suka kuliner. Wisata di kecamatan yang sama dengan jadwal pertama
   hari itu diberi bonus supaya perjalanan tidak bolak-balik.
3. Pilihan diundi dari beberapa kandidat terbaik (bobot sesuai skor), jadi "acak ulang" memberi
   hasil berbeda tapi tetap berkualitas. Wisata yang baru saja ditampilkan dihindari bila ada
   alternatif.
4. Budget per orang tidak pernah dilewati. Jam kunjungan disusun berurutan mulai 08:00 dan harus
   di dalam jam buka wisata (kalau jam bukanya diketahui).
"""

import math
import random
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from app.services.itinerary_rules import is_outside_open_hours

PACE_STOPS = {"SANTAI": 2, "SEDANG": 3, "PADAT": 4}
FOOD_SLUG = "kuliner"
NOT_VISITS = frozenset({"akomodasi", "penginapan", "transportasi", "jasa-pemandu"})  # bukan "tempat dikunjungi"

DAY_START = time(8, 0)
DAY_END = time(20, 0)
GAP_MINUTES = 30  # perjalanan antarlokasi
VISIT_MINUTES = 120
FOOD_MINUTES = 60
LUNCH_NOT_BEFORE = time(11, 30)
LUNCH_NOT_AFTER = time(14, 0)  # makan siang paling lambat mulai 14:00

PREFERRED_CATEGORY_BONUS = 0.25
PREFERRED_DISTRICT_BONUS = 0.10
SAME_DISTRICT_BONUS = 0.08
RECENTLY_SHOWN_PENALTY = 0.6  # "acak ulang" menghindari hasil sebelumnya
TOP_K = 5
TEMPERATURE = 0.06


@dataclass(frozen=True)
class PlanCandidate:
    id: str
    name: str
    category_id: int
    category_slug: str
    district_id: int
    cost: int  # biaya per orang
    open_hours: dict | None
    score: float  # skor rekomendasi 0-1 (SDD 7.5)
    quality: float = 0.5  # 0-1
    crowd_level: str | None = None
    popularity: float = 0.0  # 0-1
    liked_category: bool = False  # kategori yang sering difavoritkan/dirating tinggi


@dataclass(frozen=True)
class PlannedStop:
    destination_id: str
    day_no: int
    start: time
    end: time
    cost: int
    reason: str | None = None


@dataclass
class PlanRequest:
    dates: Sequence[date]
    stops_per_day: int
    budget_per_person: int | None  # None = tanpa batas
    preferred_categories: frozenset[int] = frozenset()
    preferred_districts: frozenset[int] = frozenset()
    fixed: Sequence[PlannedStop] = ()  # jadwal yang dipertahankan (manual / dikunci)
    avoid: frozenset[str] = frozenset()  # baru saja ditampilkan
    seed: int | None = None


@dataclass
class PlanResult:
    stops: list[PlannedStop] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ---------------- Waktu ----------------


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _time(minutes: int) -> time:
    minutes = max(0, min(minutes, 23 * 60 + 59))
    return time(minutes // 60, minutes % 60)


def visit_minutes(candidate: PlanCandidate) -> int:
    return FOOD_MINUTES if candidate.category_slug == FOOD_SLUG else VISIT_MINUTES


def _slot_fits(candidate: PlanCandidate, day: date, start: int, end: int) -> bool:
    if end > _minutes(DAY_END):
        return False
    return not is_outside_open_hours(candidate.open_hours, day, _time(start), _time(end))


Busy = Sequence[tuple[int, int]]  # jadwal yang sudah ada di hari itu (menit mulai, menit selesai)


def _earliest_fit(
    candidate: PlanCandidate,
    day: date,
    cursor: int,
    busy: Busy = (),
    latest_start: int | None = None,
) -> tuple[int, int] | None:
    """Jam mulai paling awal >= cursor yang di dalam jam buka dan tidak bentrok dengan jadwal
    yang sudah ada (plus jeda perjalanan). Dicoba tiap 30 menit; jadwal lain dilompati."""
    duration = visit_minutes(candidate)
    latest = _minutes(DAY_END) - duration
    if latest_start is not None:
        latest = min(latest, latest_start)
    start = cursor
    while start <= latest:
        end = start + duration
        clash = next((b for b in busy if start < b[1] + GAP_MINUTES and b[0] < end + GAP_MINUTES), None)
        if clash is not None:
            start = clash[1] + GAP_MINUTES
            continue
        if _slot_fits(candidate, day, start, end):
            return start, end
        start += 30
    return None


# ---------------- Skor & alasan ----------------


def adjusted_score(candidate: PlanCandidate, request: PlanRequest, anchor_district: int | None) -> float:
    score = candidate.score
    if candidate.category_id in request.preferred_categories:
        score += PREFERRED_CATEGORY_BONUS
    if candidate.district_id in request.preferred_districts:
        score += PREFERRED_DISTRICT_BONUS
    if anchor_district is not None and candidate.district_id == anchor_district:
        score += SAME_DISTRICT_BONUS
    if candidate.id in request.avoid:
        score -= RECENTLY_SHOWN_PENALTY
    return score


def reason_for(
    candidate: PlanCandidate, request: PlanRequest, anchor_district: int | None, *, lunch: bool = False
) -> str:
    reasons = []
    if candidate.category_id in request.preferred_categories or candidate.liked_category:
        reasons.append("Sesuai kategori favoritmu")
    if candidate.quality >= 0.7:
        reasons.append("Kualitas tinggi")
    if candidate.crowd_level == "SEPI":
        reasons.append("Sedang sepi")
    if candidate.popularity >= 0.6:
        reasons.append("Populer")
    if candidate.cost == 0:
        reasons.append("Gratis")
    if lunch:
        reasons.insert(0, "Makan siang")
    if anchor_district is not None and candidate.district_id == anchor_district and len(reasons) < 2:
        reasons.append("Searah, kecamatan yang sama")
    return " · ".join(reasons[:2]) or "Direkomendasikan untukmu"


def _weighted_pick(options: list[tuple[PlanCandidate, float]], rng: random.Random) -> PlanCandidate:
    """Undi satu dari TOP_K terbaik; makin tinggi skor makin besar peluangnya."""
    options = sorted(options, key=lambda o: (-o[1], o[0].id))[:TOP_K]
    best = options[0][1]
    weights = [math.exp((score - best) / TEMPERATURE) for _, score in options]
    return rng.choices([c for c, _ in options], weights=weights, k=1)[0]


def food_lover(candidate: PlanCandidate, request: PlanRequest) -> bool:
    """Kuliner boleh di luar jam makan siang kalau kategorinya dipilih / sering difavoritkan."""
    return candidate.category_id in request.preferred_categories or candidate.liked_category


def usable(candidate: PlanCandidate, request: PlanRequest) -> bool:
    if candidate.category_slug in NOT_VISITS and candidate.category_id not in request.preferred_categories:
        return False
    return True


# ---------------- Penyusun ----------------


def _feasible_options(
    pool: Sequence[PlanCandidate],
    request: PlanRequest,
    *,
    day: date,
    cursor: int,
    anchor: int | None,
    accept,
    busy: Busy = (),
    latest_start: int | None = None,
) -> list[tuple[PlanCandidate, float, tuple[int, int]]]:
    """Sampai TOP_K kandidat terbaik yang lolos `accept` dan muat di jam buka.

    Kandidat diurutkan skornya dulu, jadi jam buka hanya dicek untuk kandidat teratas
    (cepat walaupun ada ribuan wisata).
    """
    scored = sorted(((c, adjusted_score(c, request, anchor)) for c in pool if accept(c)), key=lambda o: (-o[1], o[0].id))
    options = []
    for candidate, score in scored:
        fit = _earliest_fit(candidate, day, cursor, busy, latest_start)
        if fit is not None:
            options.append((candidate, score, fit))
            if len(options) >= TOP_K:
                break
    return options


def plan_itinerary(candidates: Iterable[PlanCandidate], request: PlanRequest) -> PlanResult:
    rng = random.Random(request.seed)
    pool = [c for c in candidates if usable(c, request)]
    by_id = {c.id: c for c in pool}
    used: set[str] = {s.destination_id for s in request.fixed}
    spent = sum(s.cost for s in request.fixed)
    budget = request.budget_per_person
    result = PlanResult()

    fixed_by_day: dict[int, list[PlannedStop]] = {}
    for stop in request.fixed:
        fixed_by_day.setdefault(stop.day_no, []).append(stop)
    slots_per_day = {
        day_no: max(request.stops_per_day - len(fixed_by_day.get(day_no, [])), 0)
        for day_no in range(1, len(request.dates) + 1)
    }
    wanted = sum(slots_per_day.values())
    slots_left = wanted

    for day_no, day in enumerate(request.dates, start=1):
        fixed_today = sorted(fixed_by_day.get(day_no, []), key=lambda s: _minutes(s.start))
        # Isi dari pagi; jadwal yang dipertahankan dilompati (bukan "mulai setelah yang terakhir").
        busy = [(_minutes(s.start), _minutes(s.end)) for s in fixed_today]
        cursor = _minutes(DAY_START)
        anchor = by_id[fixed_today[0].destination_id].district_id if fixed_today and fixed_today[0].destination_id in by_id else None
        has_lunch = any(by_id.get(s.destination_id) and by_id[s.destination_id].category_slug == FOOD_SLUG for s in fixed_today)
        lunch_needed = request.stops_per_day >= 3 and not has_lunch
        per_category: Counter = Counter(by_id[s.destination_id].category_id for s in fixed_today if s.destination_id in by_id)
        slots = slots_per_day[day_no]

        while slots > 0:
            slots_left -= 1
            last_slot = slots == 1
            if lunch_needed and cursor > _minutes(LUNCH_NOT_AFTER):
                lunch_needed = False  # sudah terlalu sore untuk makan siang
            want_food = lunch_needed and (cursor >= _minutes(LUNCH_NOT_BEFORE) - GAP_MINUTES or last_slot)
            unused_costs = sorted(c.cost for c in pool if c.id not in used)
            cheapest = unused_costs[0] if unused_costs else 0
            second = unused_costs[1] if len(unused_costs) > 1 else cheapest

            def accept(candidate: PlanCandidate) -> bool:
                if candidate.id in used:
                    return False
                is_food = candidate.category_slug == FOOD_SLUG
                if want_food and not is_food:
                    return False
                if not want_food and is_food and not food_lover(candidate, request):
                    return False  # kuliner untuk makan siang, kecuali user memang suka kuliner
                if per_category[candidate.category_id] >= 2:
                    return False  # variasi: maks. 2 kategori sama per hari
                if budget is not None:
                    reserve_each = second if candidate.cost == cheapest else cheapest
                    if spent + candidate.cost + reserve_each * slots_left > budget:
                        return False  # sisakan budget untuk jadwal berikutnya
                return True

            options = _feasible_options(
                pool,
                request,
                day=day,
                # makan siang tidak sebelum 11:00 walaupun slotnya kosong lebih pagi
                cursor=max(cursor, _minutes(LUNCH_NOT_BEFORE) - GAP_MINUTES) if want_food else cursor,
                anchor=anchor,
                accept=accept,
                busy=busy,
                latest_start=_minutes(LUNCH_NOT_AFTER) if want_food else None,
            )
            if not options and want_food:
                lunch_needed = False  # tidak ada kuliner yang cocok: lanjut tanpa makan siang
                slots_left += 1
                continue
            slots -= 1
            if not options:
                continue
            chosen = _weighted_pick([(c, score) for c, score, _ in options], rng)
            start, end = next(fit for c, _, fit in options if c.id == chosen.id)
            result.stops.append(
                PlannedStop(
                    destination_id=chosen.id,
                    day_no=day_no,
                    start=_time(start),
                    end=_time(end),
                    cost=chosen.cost,
                    reason=reason_for(chosen, request, anchor, lunch=want_food),
                )
            )
            busy.append((start, end))
            used.add(chosen.id)
            spent += chosen.cost
            per_category[chosen.category_id] += 1
            if chosen.category_slug == FOOD_SLUG:
                lunch_needed = False
            if anchor is None:
                anchor = chosen.district_id
            cursor = end + GAP_MINUTES

    filled = len(result.stops)
    if filled < wanted:
        why = "budget terlalu kecil atau pilihan wisata yang cocok tidak cukup"
        if budget is not None and budget <= 0:
            why = "budget 0, jadi hanya wisata gratis yang dipakai"
        result.notes.append(f"Hanya {filled} dari {wanted} jadwal terisi: {why}.")
    if request.avoid and any(s.destination_id in request.avoid for s in result.stops):
        result.notes.append("Sebagian wisata sama dengan sebelumnya karena pilihan yang cocok terbatas.")
    return result


# ---------------- Ganti satu jadwal ----------------


def reroll_stop(
    candidates: Iterable[PlanCandidate],
    request: PlanRequest,
    *,
    target: PlannedStop,
    day: date,
    other_stops: Sequence[PlannedStop],
    exclude: set[str],
) -> PlannedStop | None:
    """Alternatif untuk satu jadwal: jam mulai sama, tidak bertabrakan dengan jadwal lain di hari
    itu, dan tetap di dalam budget (biaya jadwal lama dikembalikan dulu)."""
    rng = random.Random(request.seed)
    by_id = {c.id: c for c in candidates}
    start = _minutes(target.start)
    same_day = sorted((s for s in other_stops if s.day_no == target.day_no), key=lambda s: _minutes(s.start))
    later = [_minutes(s.start) for s in same_day if _minutes(s.start) > start]
    limit = min(later) - GAP_MINUTES if later else _minutes(DAY_END)
    spent_without = sum(s.cost for s in other_stops)
    anchor = by_id[same_day[0].destination_id].district_id if same_day and same_day[0].destination_id in by_id else None
    options = []
    for candidate in by_id.values():
        if candidate.id in exclude or not usable(candidate, request):
            continue
        if request.budget_per_person is not None and spent_without + candidate.cost > request.budget_per_person:
            continue
        end = min(start + visit_minutes(candidate), limit)
        if end - start < 30 or not _slot_fits(candidate, day, start, end):
            continue
        options.append((candidate, adjusted_score(candidate, request, anchor)))
    if not options:
        return None
    chosen = _weighted_pick(options, rng)
    end = min(start + visit_minutes(chosen), limit)
    return PlannedStop(
        destination_id=chosen.id,
        day_no=target.day_no,
        start=_time(start),
        end=_time(end),
        cost=chosen.cost,
        reason=reason_for(
            chosen,
            request,
            anchor,
            lunch=chosen.category_slug == FOOD_SLUG
            and _minutes(LUNCH_NOT_BEFORE) - GAP_MINUTES <= start <= _minutes(LUNCH_NOT_AFTER),
        ),
    )


def date_range(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def as_planned(day_no: int, start: time | None, end: time | None, destination_id: str, cost: int) -> PlannedStop:
    """Jadwal yang sudah ada -> PlannedStop. Jadwal tanpa jam dianggap 08:00-10:00."""
    start = start or DAY_START
    end = end or _time(_minutes(start) + VISIT_MINUTES)
    return PlannedStop(destination_id=destination_id, day_no=day_no, start=start, end=end, cost=cost)

