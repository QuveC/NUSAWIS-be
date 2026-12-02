"""Fuzzy rating metode Sugeno (SDD 7.4).

Input : R = rata-rata rating (1-5), N = jumlah ulasan.
Output: quality_score 0-100, disimpan di destinations.quality_score.

Fungsi murni (ADR-05): tidak menyentuh database, jadi mudah diuji dan disesuaikan.
Parameter di bawah sama persis dengan tabel di SDD 7.4 [D-05].
"""

import math

INF = math.inf

# Himpunan fuzzy, bentuk trapesium (a, b, c, d)
R_SETS = {
    "rendah": (1, 1, 2, 3),
    "sedang": (2, 3, 3, 4),
    "tinggi": (3, 4, 5, 5),
}
N_SETS = {
    "sedikit": (0, 0, 3, 8),
    "cukup": (3, 8, 15, 30),
    "banyak": (15, 30, INF, INF),
}

# Rule base: (himpunan R, himpunan N) -> nilai output konstanta z
RULES = {
    ("rendah", "sedikit"): 35, ("rendah", "cukup"): 25, ("rendah", "banyak"): 20,
    ("sedang", "sedikit"): 50, ("sedang", "cukup"): 55, ("sedang", "banyak"): 60,
    ("tinggi", "sedikit"): 65, ("tinggi", "cukup"): 80, ("tinggi", "banyak"): 90,
}  # fmt: skip

NEUTRAL_RATING = 3  # SDD: tanpa rating, R diganti 3 (netral)


def trapezoid(x: float, a: float, b: float, c: float, d: float) -> float:
    """Derajat keanggotaan x pada trapesium (a, b, c, d), nilainya 0 sampai 1.

        1 |      b______c
          |     /        \\
        0 |____a          d____
    """
    if b <= x <= c:
        return 1.0
    if a < x < b:
        return (x - a) / (b - a)  # sisi naik
    if c < x < d:
        return (d - x) / (d - c)  # sisi turun
    return 0.0


def quality_score(avg_rating: float | None, rating_count: int) -> float:
    """Skor kualitas 0-100 dari rata-rata rating dan jumlah ulasan.

    Langkah Sugeno:
    1. Fuzzifikasi: hitung derajat R dan N di tiap himpunan.
    2. Kekuatan aturan w = min(derajat R, derajat N).
    3. Skor = jumlah(w x z) / jumlah(w).
    """
    r = avg_rating if rating_count > 0 and avg_rating is not None else NEUTRAL_RATING
    r_degree = {name: trapezoid(r, *abcd) for name, abcd in R_SETS.items()}
    n_degree = {name: trapezoid(rating_count, *abcd) for name, abcd in N_SETS.items()}

    total_weight = total = 0.0
    for (r_set, n_set), z in RULES.items():
        w = min(r_degree[r_set], n_degree[n_set])
        total_weight += w
        total += w * z

    if total_weight == 0:  # tidak terjadi untuk R 1-5 & N >= 0, hanya pengaman
        return 50.0
    return round(total / total_weight, 2)
