"""Bentuk respons yang dipakai bersama (SDD 8.1)."""

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageMeta(BaseModel):
    page: int = Field(description="Halaman saat ini, mulai dari 1")
    per_page: int = Field(description="Jumlah data per halaman")
    total: int = Field(description="Jumlah seluruh data yang cocok")


class Page(BaseModel, Generic[T]):
    """Respons daftar: `{ "data": [...], "meta": { "page", "per_page", "total" } }`."""

    data: list[T]
    meta: PageMeta


class Message(BaseModel):
    message: str


class ErrorDetail(BaseModel):
    code: str = Field(examples=["VALIDATION_FAILED"])
    message: str = Field(examples=["Data tidak valid"])
    details: dict[str, str] = Field(
        default_factory=dict, description="Pesan per field (untuk VALIDATION_FAILED)"
    )


class ErrorResponse(BaseModel):
    """Bentuk semua error API: `{ "error": { "code", "message", "details" } }`."""

    error: ErrorDetail
