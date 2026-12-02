import uuid

from pydantic import BaseModel


class FavoriteStatus(BaseModel):
    destination_id: uuid.UUID
    is_favorite: bool
