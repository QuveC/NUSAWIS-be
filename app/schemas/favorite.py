import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.home import DestinationCard


class FavoriteStatus(BaseModel):
    destination_id: uuid.UUID
    is_favorite: bool


class FavoriteCard(DestinationCard):
    favorited_at: datetime = Field(description="Waktu wisata ini ditambahkan ke favorit")


class FavoritePage(BaseModel):
    items: list[FavoriteCard] = Field(description="Urut dari yang terakhir difavoritkan")
    total: int | None = Field(
        description="Jumlah seluruh favorit. Hanya dihitung di halaman pertama (tanpa cursor)."
    )
    limit: int
    has_more: bool
    next_cursor: str | None = Field(description="Kirim sebagai ?cursor= untuk halaman berikutnya")
