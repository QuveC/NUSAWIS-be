"""Perapian teks input yang dipakai beberapa schema."""

import re

CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # selain tab & baris baru


def clean_single_line(value: str | None) -> str | None:
    """Rapikan spasi berlebih. Kosong / spasi saja -> None."""
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


def clean_multiline(value: str | None) -> str | None:
    """Seperti clean_single_line, tapi baris baru dipertahankan (maks. satu baris kosong)."""
    if value is None:
        return None
    if CONTROL_CHARS.search(value):
        raise ValueError("Mengandung karakter yang tidak diizinkan")
    lines = [" ".join(line.split()) for line in value.strip().splitlines()]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return cleaned or None
