import math
import random
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from app.services.itinerary_rules import is_outside_open_hours

PACE_STOPS = {"SANTAI": 2, "SEDANG": 3, "PADAT": 4}
FOOD_SLUG = "kuliner"
NOT_VISITS = frozenset({"akomodasi", "penginapan", "transportasi", "jasa-pemandu"})

DAY_START = time(8, 0)
DAY_END = time(20, 0)
GAP_MINUTES = 30
VISIT_MINUTES = 120
FOOD_MINUTES = 60
LUNCH_NOT_BEFORE = time(11, 30)
LUNCH_NOT_AFTER = time(14, 0)

PREFERRED_CATEGORY_BONUS = 2.0
PREFERRED_DISTRICT_BONUS = 0.10
SAME_DISTRICT_BONUS = 0.08
RECENTLY_SHOWN_PENALTY = 0.6
TOP_K = 5
TEMPERATURE = 0.06


@dataclass(frozen=True)
class PlanCandidate:
    id: str
    name: str
    category_id: int
    category_slug: str
    district_id: int
    cost: int
    open_hours: dict | None
    score: float
    quality: float = 0.5
    crowd_level: str | None = None
    popularity: float = 0.0
    liked_category: bool = False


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
    budget_per_person: int | None
    preferred_categories: frozenset[int] = frozenset()
    preferred_districts: frozenset[int] = frozenset()
    fixed: Sequence[PlannedStop] = ()
    avoid: frozenset[str] = frozenset()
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


Busy = Sequence[tuple[int, int]]


def _earliest_fit(
    candidate: PlanCandidate,
    day: date,
    cursor: int,
    busy: Busy = (),
    latest_start: int | None = None,
) -> tuple[int, int] | None:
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
    if candidate.category_id in request.preferred_categories:
        reasons.append("Sesuai kategori pilihanmu")
    elif candidate.liked_category and not request.preferred_categories:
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
    options = sorted(options, key=lambda o: (-o[1], o[0].id))[:TOP_K]
    best = options[0][1]
    weights = [math.exp((score - best) / TEMPERATURE) for _, score in options]
    return rng.choices([c for c, _ in options], weights=weights, k=1)[0]


def food_lover(candidate: PlanCandidate, request: PlanRequest) -> bool:
    if request.preferred_categories:
        return candidate.category_id in request.preferred_categories
    return candidate.liked_category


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
                lunch_needed = False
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
                    return False
                if per_category[candidate.category_id] >= 2:
                    return False
                if budget is not None:
                    reserve_each = second if candidate.cost == cheapest else cheapest
                    if spent + candidate.cost + reserve_each * slots_left > budget:
                        return False
                return True

            options = _feasible_options(
                pool,
                request,
                day=day,
                cursor=max(cursor, _minutes(LUNCH_NOT_BEFORE) - GAP_MINUTES) if want_food else cursor,
                anchor=anchor,
                accept=accept,
                busy=busy,
                latest_start=_minutes(LUNCH_NOT_AFTER) if want_food else None,
            )
            if not options and want_food:
                lunch_needed = False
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
    start = start or DAY_START
    end = end or _time(_minutes(start) + VISIT_MINUTES)
    return PlannedStop(destination_id=destination_id, day_no=day_no, start=start, end=end, cost=cost)

