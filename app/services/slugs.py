"""Pembuatan slug URL: 'Pantai Pasir Putih!' -> 'pantai-pasir-putih'."""

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session


def slugify(text: str, fallback: str = "item") -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug or fallback


def unique_slug(db: Session, column, base: str, max_length: int) -> str:
    """`base`, atau `base-2`, `base-3`, ... yang belum dipakai di `column`."""
    base = base[:max_length].strip("-") or "item"
    taken = set(db.scalars(select(column).where(column.like(f"{base}%"))))
    if base not in taken:
        return base
    n = 2
    while True:
        suffix = f"-{n}"
        candidate = base[: max_length - len(suffix)].strip("-") + suffix
        if candidate not in taken:
            return candidate
        n += 1
