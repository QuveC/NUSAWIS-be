import math

INF = math.inf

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

RULES = {
    ("rendah", "sedikit"): 35, ("rendah", "cukup"): 25, ("rendah", "banyak"): 20,
    ("sedang", "sedikit"): 50, ("sedang", "cukup"): 55, ("sedang", "banyak"): 60,
    ("tinggi", "sedikit"): 65, ("tinggi", "cukup"): 80, ("tinggi", "banyak"): 90,
}  # fmt: skip

NEUTRAL_RATING = 3


def trapezoid(x: float, a: float, b: float, c: float, d: float) -> float:
    if b <= x <= c:
        return 1.0
    if a < x < b:
        return (x - a) / (b - a)
    if c < x < d:
        return (d - x) / (d - c)
    return 0.0


def quality_score(avg_rating: float | None, rating_count: int) -> float:
    r = avg_rating if rating_count > 0 and avg_rating is not None else NEUTRAL_RATING
    r_degree = {name: trapezoid(r, *abcd) for name, abcd in R_SETS.items()}
    n_degree = {name: trapezoid(rating_count, *abcd) for name, abcd in N_SETS.items()}

    total_weight = total = 0.0
    for (r_set, n_set), z in RULES.items():
        w = min(r_degree[r_set], n_degree[n_set])
        total_weight += w
        total += w * z

    if total_weight == 0:
        return 50.0
    return round(total / total_weight, 2)
