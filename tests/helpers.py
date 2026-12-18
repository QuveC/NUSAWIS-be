"""Fungsi bantu yang dipakai banyak file test."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import update

from app.models.destination import (
    Category,
    CrowdLevel,
    CrowdStatus,
    DataStatus,
    Destination,
    DestinationPhoto,
    District,
)
from app.models.user import User, UserRole

API = "/api/v1"
PASSWORD = "Rahasia#123"
PHOTO_COVER = "https://example.com/foto/batu-bolong-senja.jpg"
PHOTO_SECOND = "https://example.com/foto/batu-bolong-pasir.jpg"


# ---------------- Akun ----------------


def register(client, email="tester@example.com", password=PASSWORD, **extra):
    return client.post(
        f"{API}/auth/register", json={"name": "Tester", "email": email, "password": password, **extra}
    )


def login(client, email="tester@example.com", password=PASSWORD):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def auth_headers(client, email="tester@example.com", role: UserRole | None = None, db=None) -> dict:
    """Daftar + login, lalu kembalikan header Bearer berisi token sesi dari cookie.

    Cookie di client dikosongkan lagi, supaya satu test bisa memakai beberapa akun
    sekaligus (masing-masing lewat header-nya sendiri).
    """
    register(client, email=email)
    if role is not None:
        db.execute(update(User).where(User.email == email).values(role=role))
        db.commit()
    response = login(client, email=email)
    assert response.status_code == 200, response.text
    token = response.cookies["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def error_of(response) -> dict:
    """Bagian `error` dari respons error (SDD 8.1)."""
    body = response.json()
    assert set(body) == {"error"}, body
    assert set(body["error"]) == {"code", "message", "details"}, body
    return body["error"]


# ---------------- Data destinasi ----------------

N_PUBLISHED = 25


def seed_destinations(db) -> list[Destination]:
    """25 destinasi PUBLISHED + 1 DRAFT, dengan harga, fasilitas, rating bervariasi."""
    db.add_all(
        [
            Category(id=1, name="Objek Wisata", slug="objek-wisata"),
            Category(id=2, name="Kuliner", slug="kuliner"),
            Category(id=3, name="Akomodasi", slug="akomodasi"),  # sengaja kosong
            District(id=1, name="Kuta"),
            District(id=2, name="Ubud"),
        ]
    )
    db.flush()

    base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    destinations = []
    for i in range(N_PUBLISHED):
        category_id = 1 if i < 15 else 2
        name = f"{'Pantai' if category_id == 1 else 'Warung'} Wisata {i:02d}"
        description = None
        if i == 0:
            name, description = "Pantai Batu Bolong", "Pantai berpasir hitam, cocok untuk selancar"
        price_min = None if i % 6 == 5 else (i % 5) * 10_000  # 0 = gratis, None = belum diisi
        destinations.append(
            Destination(
                category_id=category_id,
                district_id=1 + i % 2,
                name=name,
                slug=f"wisata-{i:02d}",
                description=description,
                address=f"Jl. Wisata No. {i}",
                status=DataStatus.PUBLISHED,
                avg_rating=Decimal("3.0") + Decimal("0.5") * (i % 4),  # banyak nilai kembar
                rating_count=i % 3,
                price_min=price_min,
                price_max=price_min + 5_000 if price_min else price_min,
                facilities=["Parkir"] + (["Toilet"] if i % 2 == 0 else []),
                capacity=100,
                created_at=base_time + timedelta(days=i),
                updated_at=base_time + timedelta(days=(i * 7) % 25),
            )
        )
    destinations.append(
        Destination(
            category_id=1, district_id=1, name="Pantai Rahasia", slug="pantai-rahasia",
            address="Jl. Rahasia", status=DataStatus.DRAFT, avg_rating=Decimal("5.0"),
        )
    )
    db.add_all(destinations)
    db.flush()
    db.add_all(
        [
            # sengaja dibalik: urutan harus mengikuti sort_order, bukan urutan simpan
            DestinationPhoto(destination_id=destinations[0].id, url=PHOTO_SECOND, caption="Pasir", sort_order=1),
            DestinationPhoto(destination_id=destinations[0].id, url=PHOTO_COVER, caption="Senja", sort_order=0),
        ]
    )
    db.commit()
    return destinations


def set_crowd(db, destination, level: CrowdLevel, visitors: int, hours_ago: float = 0) -> None:
    db.add(
        CrowdStatus(
            destination_id=destination.id,
            level=level,
            current_visitors=visitors,
            updated_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
        )
    )
    db.commit()
