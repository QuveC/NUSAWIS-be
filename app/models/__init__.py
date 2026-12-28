"""Semua model diimpor di sini supaya terdaftar sebelum Base.metadata.create_all()."""

from app.models.business import Business, BusinessPhoto, BusinessProduct, BusinessStatus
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
from app.models.itinerary import Itinerary, ItineraryItem
from app.models.operations import DestinationManager, VisitorLog, VisitType
from app.models.rating import Rating
from app.models.system import AuditLog, Facility, SearchLog, SystemSetting, VisitLog
from app.models.user import User, UserRole

__all__ = [
    "AuditLog",
    "BusinessPhoto",
    "BusinessProduct",
    "Facility",
    "SearchLog",
    "SystemSetting",
    "VisitLog",
    "Business",
    "BusinessStatus",
    "Category",
    "CrowdLevel",
    "CrowdStatus",
    "DataStatus",
    "Destination",
    "DestinationManager",
<<<<<<< HEAD
    "DestinationPhoto",
=======
>>>>>>> 4fc5b0e305ba0b832259e6e3662af2b43a56482a
    "District",
    "Favorite",
    "Itinerary",
    "ItineraryItem",
    "Rating",
    "User",
    "UserRole",
    "VisitType",
    "VisitorLog",
]
