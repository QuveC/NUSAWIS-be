"""Semua model diimpor di sini supaya terdaftar sebelum Base.metadata.create_all()."""

from app.models.business import Business, BusinessStatus
from app.models.destination import (
    Category,
    CrowdLevel,
    CrowdStatus,
    DataStatus,
    Destination,
    DestinationPhoto,
    District,
)
from app.models.favorite import Favorite
from app.models.rating import Rating
from app.models.user import User, UserRole

__all__ = [
    "Business",
    "BusinessStatus",
    "Category",
    "CrowdLevel",
    "CrowdStatus",
    "DataStatus",
    "Destination",
    "DestinationPhoto",
    "District",
    "Favorite",
    "Rating",
    "User",
    "UserRole",
]
