from fastapi import APIRouter

from app.api.v1.endpoints import auth, business, favorite, home, rating, user

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(user.router)
api_router.include_router(favorite.router)
api_router.include_router(rating.router)
api_router.include_router(business.router)
api_router.include_router(home.router)
api_router.include_router(rating.public_router)
