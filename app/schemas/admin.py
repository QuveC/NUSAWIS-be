"""Bentuk data fitur Admin (SDD 2, 6.1, 8.2): data dasar, destinasi, akun, penugasan, audit."""

import re
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.destination import DataStatus
from app.models.user import UserRole
from app.schemas.pengelola import DestinationUpdate
from app.schemas.text import CONTROL_CHARS, clean_single_line
from app.schemas.user import RegisterRequest

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _clean_label(value: str | None) -> str | None:
    if value is None:
        return None
    if CONTROL_CHARS.search(value) or re.search(r"[<>]", value):
        raise ValueError("Mengandung karakter yang tidak diizinkan")
    cleaned = clean_single_line(value)
    if not cleaned:
        raise ValueError("Tidak boleh kosong")
    return cleaned


def _check_slug(value: str | None) -> str | None:
    if value is not None and not SLUG_PATTERN.match(value):
        raise ValueError("Slug hanya huruf kecil, angka, dan tanda -")
    return value


# ---------------- Data dasar ----------------


class CategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=50)
    slug: str | None = Field(default=None, max_length=50, description="Kosong = dibuat dari nama")

    _name = field_validator("name")(_clean_label)
    _slug = field_validator("slug")(_check_slug)


class CategoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=50)
    slug: str | None = Field(default=None, max_length=50)

    _name = field_validator("name")(_clean_label)
    _slug = field_validator("slug")(_check_slug)


class CategoryCount(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    destination_count: int = Field(description="Jumlah wisata PUBLISHED")


class NameIn(BaseModel):
    """Kecamatan / fasilitas."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=80)

    _name = field_validator("name")(_clean_label)


class NamedItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class DistrictCount(NamedItem):
    destination_count: int = Field(description="Jumlah wisata PUBLISHED")


class CrowdThresholdsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sedang: float = Field(gt=0, lt=1, description="Rasio mulai SEDANG, default 0.40")
    ramai: float = Field(gt=0, le=2, description="Rasio di atas ini RAMAI, default 0.75")

    @model_validator(mode="after")
    def _ordered(self):
        if self.ramai <= self.sedang:
            raise ValueError("Ambang RAMAI harus lebih besar dari ambang SEDANG")
        return self


class CrowdThresholdsOut(BaseModel):
    sedang: float
    ramai: float


# ---------------- Destinasi ----------------


class DestinationCreate(DestinationUpdate):
    """Destinasi baru (Admin). Default DRAFT; terbit setelah dicek (SDD 5.5)."""

    name: str = Field(min_length=2, max_length=150)
    category_id: int = Field(ge=1, le=32767)
    district_id: int = Field(ge=1, le=32767)
    address: str = Field(min_length=3, max_length=500)
    status: DataStatus = DataStatus.DRAFT
    slug: str | None = Field(default=None, max_length=170, description="Kosong = dibuat dari nama")
    force: bool = Field(
        default=False, description="true = tetap simpan walaupun ada wisata dengan nama mirip"
    )

    _slug = field_validator("slug")(_check_slug)


class PhotoUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caption: str | None = Field(default=None, max_length=150)
    sort_order: int | None = Field(default=None, ge=0, le=1000)

    _caption = field_validator("caption")(lambda v: clean_single_line(v))


class PhotoAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    caption: str | None
    sort_order: int


# ---------------- Akun ----------------


class UserCreate(RegisterRequest):
    """Admin membuat akun (mis. Pengelola) dengan peran tertentu."""

    role: UserRole = UserRole.PENGELOLA


class RoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: UserRole


class ActiveUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class UserAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: EmailStr
    role: UserRole
    is_active: bool
    created_at: datetime


class ManagerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: EmailStr
    is_active: bool


# ---------------- Audit ----------------


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: str
    action: str
    actor_id: uuid.UUID | None
    actor_name: str | None = None
    diff: dict[str, Any] | None
    created_at: datetime

