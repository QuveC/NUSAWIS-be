import re

CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_single_line(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


def clean_multiline(value: str | None) -> str | None:
    if value is None:
        return None
    if CONTROL_CHARS.search(value):
        raise ValueError("Mengandung karakter yang tidak diizinkan")
    lines = [" ".join(line.split()) for line in value.strip().splitlines()]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return cleaned or None
