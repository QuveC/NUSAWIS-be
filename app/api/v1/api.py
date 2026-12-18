"""Daftar semua router API v1. Setiap endpoint mengikuti SDD bab 8.2."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    auth,
    businesses,
    destinations,
    favorites,
    itineraries,
    pengelola,
    ratings,
    recommendations,
    users,
)
from app.schemas.common import ErrorResponse

# Contoh bentuk error untuk dokumentasi Swagger (/docs).
_error = {"model": ErrorResponse}

api_router = APIRouter(responses={400: _error, 401: _error, 403: _error, 404: _error, 422: _error})
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(destinations.router)
api_router.include_router(ratings.router)
api_router.include_router(favorites.router)
api_router.include_router(businesses.router)
api_router.include_router(recommendations.router)
api_router.include_router(itineraries.router)
api_router.include_router(pengelola.destinations_router)
api_router.include_router(pengelola.dashboard_router)
api_router.include_router(admin.router)
