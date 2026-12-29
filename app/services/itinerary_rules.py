"""Aturan itinerary & budget (SDD 7.7). Fungsi murni (ADR-05): tanpa database.

- Biaya default per item = (price_min + price_max) / 2, boleh diubah user.
- Total = jumlah est_cost semua item x num_people. Ringkasan juga per hari.
  Status OK / OVER kalau budget_limit diisi.
- Jadwal di hari yang sama tidak boleh bertabrakan: a.start < b.end dan b.start < a.end.
- Peringatan (bukan penolakan): di luar jam buka, atau wisata sedang RAMAI.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, time

# ---------------- Biaya ----------------


def default_cost(price_min: int | None, price_max: int | None) -> int:
    """Perkiraan biaya per orang dari harga destinasi. Harga belum diisi -> 0."""
    prices = [p for p in (price_min, price_max) if p is not None]
    if not prices:
        return 0
    return (sum(prices) + len(prices) // 2) // len(prices)  # rata-rata, dibulatkan


# ---------------- Jadwal bertabrakan ----------------


@dataclass(frozen=True)
class Slot:
    day_no: int
    start: time | None
    end: time | None


def find_conflicts(slots: Sequence[Slot]) -> dict[int, int]:
    """{indeks item: indeks item lain yang bertabrakan}. Item tanpa jam tidak dicek."""
    conflicts: dict[int, int] = {}
    for i, a in enumerate(slots):
        if a.start is None or a.end is None:
            continue
        for j in range(i):
            b = slots[j]
            if b.day_no != a.day_no or b.start is None or b.end is None:
                continue
            if a.start < b.end and b.start < a.end:
                conflicts[i] = j
                break
    return conflicts


# ---------------- Jam buka ----------------

DAY_NAMES = ("senin", "selasa", "rabu", "kamis", "jumat", "sabtu", "minggu")  # weekday() 0-6
EVERY_DAY_KEYS = {"setiap_hari", "setiap hari", "setiaphari", "harian"}
_RANGE = re.compile(r"^\s*(\d{1,2})[:.](\d{2})\s*-\s*(\d{1,2})[:.](\d{2})\s*$")


def _day_key(key: str) -> str:
    return key.strip().lower().replace("'", "").replace("’", "")


def _days_of(key: str) -> set[int] | None:
    """'setiap_hari' -> semua hari; 'senin-jumat' -> 0..4; 'sabtu' -> {5}. Lainnya -> None."""
    key = _day_key(key)
    if key in EVERY_DAY_KEYS:
        return set(range(7))
    if key in DAY_NAMES:
        return {DAY_NAMES.index(key)}
    if "-" in key:
        first, _, last = key.partition("-")
        if first in DAY_NAMES and last in DAY_NAMES:
            a, b = DAY_NAMES.index(first), DAY_NAMES.index(last)
            span = (b - a) % 7
            return {(a + k) % 7 for k in range(span + 1)}
    return None  # mis. check_in, catatan


def _parse_range(value) -> tuple[time, time] | str | None:
    """'08:00-17:00' -> (08:00, 17:00); 'tutup' -> 'closed'; format lain -> None.

    Data lama di database memakai {"buka": "08:00", "tutup": "17:00"}; artinya sama.
    """
    if isinstance(value, dict):
        value = f"{value.get('buka')}-{value.get('tutup')}"
    if not isinstance(value, str):
        return None
    if value.strip().lower() in {"tutup", "libur", "closed"}:
        return "closed"
    match = _RANGE.match(value)
    if not match:
        return None
    h1, m1, h2, m2 = (int(g) for g in match.groups())
    if h1 > 23 or h2 > 24 or m1 > 59 or m2 > 59:
        return None
    end = time(23, 59, 59) if h2 == 24 else time(h2, m2)
    return time(h1, m1), end


def opening_ranges(open_hours, day: date) -> list[tuple[time, time]] | None:
    """Jam buka di tanggal `day`. [] = tutup. None = tidak diketahui (format tidak dikenal)."""
    if not isinstance(open_hours, dict):
        return None
    weekday = day.weekday()
    found = False
    ranges: list[tuple[time, time]] = []
    # Kunci hari spesifik (mis. "sabtu") menimpa "setiap_hari" / rentang hari.
    specific = [(k, v) for k, v in open_hours.items() if _day_key(str(k)) in DAY_NAMES]
    general = [(k, v) for k, v in open_hours.items() if _day_key(str(k)) not in DAY_NAMES]
    for group in (specific, general):
        for key, value in group:
            days = _days_of(str(key))
            if days is None or weekday not in days:
                continue
            parsed = _parse_range(value)
            if parsed is None:
                continue
            found = True
            if parsed != "closed":
                ranges.append(parsed)
        if found:
            break
    return ranges if found else None


def _within(start: time, end: time, open_at: time, close_at: time) -> bool:
    if open_at < close_at:
        return open_at <= start and end <= close_at
    # Buka lewat tengah malam, mis. 18:00-02:00
    return start >= open_at or end <= close_at


def is_outside_open_hours(open_hours, day: date, start: time | None, end: time | None) -> bool:
    """True kalau jelas di luar jam buka. Jam buka tidak diketahui -> False (tidak diperingatkan)."""
    ranges = opening_ranges(open_hours, day)
    if ranges is None:
        return False
    if not ranges:
        return True  # tutup hari itu
    if start is None or end is None:
        return False
    return not any(_within(start, end, o, c) for o, c in ranges)


# ---------------- Ringkasan budget ----------------


@dataclass(frozen=True)
class CostLine:
    day_no: int
    est_cost: int  # per orang


def budget_status(total: int, budget_limit: int | None) -> str | None:
    if budget_limit is None:
        return None
    return "OVER" if total > budget_limit else "OK"


def summarize_budget(
    lines: Sequence[CostLine], num_people: int, num_days: int, budget_limit: int | None
) -> dict:
    """Total & ringkasan per hari. Semua hari (1..num_days) tampil, termasuk yang kosong."""
    per_day = {day: [0, 0] for day in range(1, num_days + 1)}  # day -> [biaya per orang, jumlah item]
    for line in lines:
        bucket = per_day.setdefault(line.day_no, [0, 0])
        bucket[0] += line.est_cost
        bucket[1] += 1
    per_person = sum(cost for cost, _ in per_day.values())
    total = per_person * num_people
    return {
        "per_person": per_person,
        "total": total,
        "status": budget_status(total, budget_limit),
        "remaining": None if budget_limit is None else budget_limit - total,
        "days": [
            {
                "day_no": day,
                "item_count": count,
                "per_person": cost,
                "total": cost * num_people,
            }
            for day, (cost, count) in sorted(per_day.items())
        ],
    }
