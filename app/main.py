"""Titik masuk aplikasi. Jalankan: venv\\Scripts\\fastapi dev app/main.py"""

import logging

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import models  # noqa: F401  (semua model harus terdaftar sebelum create_all)
from app.api.v1.api import api_router
from app.core.config import DEFAULT_SECRET_KEY, settings
from app.core.database import Base, engine
from app.core.errors import register_error_handlers

# Membuat tabel yang BELUM ada saja (tidak mengubah tabel yang sudah ada).
# Perubahan struktur tabel dilakukan lewat script di folder sql/.
Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.PROJECT_NAME)
register_error_handlers(app)  # format error seragam (SDD 8.1)

if settings.SECRET_KEY == DEFAULT_SECRET_KEY or len(settings.SECRET_KEY) < 32:
    logging.getLogger(__name__).warning("SECRET_KEY masih default/terlalu pendek! Ganti di .env.")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith(settings.API_V1_PREFIX + "/auth"):
        response.headers["Cache-Control"] = "no-store"
    return response


# Cookie sesi hanya ikut terkirim lintas domain kalau CORS_ORIGINS diisi alamat frontend
# (bukan "*"), karena browser melarang credentials untuk origin "*".
origins = settings.cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials="*" not in origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)

# Foto hasil upload (SDD 6.3). Untuk object storage, layani file dari storage itu sendiri.
if settings.STORAGE_BACKEND == "local":
    Path(settings.MEDIA_ROOT).mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=settings.MEDIA_ROOT), name="media")


@app.get("/", tags=["Root"])
def root():
    return {"message": "API jalan"}
