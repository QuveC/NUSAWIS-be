"""Semua pengaturan aplikasi. Nilai bisa ditimpa lewat file .env atau environment variable."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET_KEY = "change-this-secret-key-in-production"  # ml-ignore E02 penanda, app memberi peringatan kalau belum diganti


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "NUSAWIS API"
    API_V1_PREFIX: str = "/api/v1"  # SDD 8.1
    DATABASE_URL: str = "sqlite:///./nusawis.db"
    REDIS_URL: str = "redis://localhost:6379/0"

    # --- Login & sesi (SDD ADR-03: JWT di cookie httpOnly, Secure, SameSite) ---
    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "nusawis-api"
    JWT_AUDIENCE: str = "nusawis-client"
    SESSION_EXPIRE_MINUTES: int = 1440  # sesi kedaluwarsa otomatis setelah 1 hari
    COOKIE_NAME: str = "access_token"
    COOKIE_SECURE: bool = True  # hanya dikirim lewat HTTPS (localhost tetap boleh di browser)
    COOKIE_SAMESITE: str = "lax"
    BCRYPT_ROUNDS: int = 12

    # --- Pembatasan percobaan login (SDD 9.2) ---
    LOGIN_RATE_LIMIT: int = 10  # percobaan per IP ...
    LOGIN_RATE_WINDOW_SECONDS: int = 60  # ... per 60 detik
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5  # gagal 5x berturut-turut -> akun dikunci
    LOGIN_LOCKOUT_SECONDS: int = 900  # selama 15 menit
    # False = kalau Redis mati, login ditolak (503) supaya pembatasan tidak bisa dilewati.
    REDIS_FAIL_OPEN: bool = False

    # --- Cache Redis ---
    USER_CACHE_TTL_SECONDS: int = 300  # data user untuk cek login tiap request
    SEARCH_CACHE_TTL_SECONDS: int = 300  # SDD 7.1: hasil pencarian di-cache 5 menit

    # --- Daftar & pencarian destinasi (SDD 7.1 - 7.3) ---
    PAGE_SIZE: int = 20  # SDD 7.2: default 20 ...
    MAX_PAGE_SIZE: int = 50  # ... maksimal 50 per halaman
    SEARCH_MAX_LENGTH: int = 100  # SDD 7.1: kata kunci maksimal 100 karakter
    SEARCH_TS_CONFIG: str = "indonesian"  # harus sama dengan kolom search_vector (D-11)
    TRIGRAM_THRESHOLD: float = 0.3  # SDD 7.1: fallback similarity(name, q) > 0.3
    CROWD_STALE_HOURS: float = 6  # SDD 7.3: data > 6 jam = belum diperbarui
    # SDD 7.3 [D-04]: rasio = pengunjung / kapasitas. < 0.40 SEPI, 0.40-0.75 SEDANG, > 0.75 RAMAI
    CROWD_SEDANG_RATIO: float = 0.40
    CROWD_RAMAI_RATIO: float = 0.75

    # --- Pengelola ---
    VISITOR_MAX_PER_INPUT: int = 10_000  # jumlah pengunjung maksimal dalam satu input
    VISITOR_STATS_MAX_DAYS: int = 31  # rentang statistik pengunjung maksimal

    # --- Rekomendasi (SDD 7.5 - 7.6) ---
    RECO_CACHE_TTL_SECONDS: int = 600  # SDD 7.5: cache per user 10 menit
    RECO_DEFAULT_LIMIT: int = 10
    RECO_MAX_LIMIT: int = 20

    # --- Itinerary (SDD 7.7) ---
    ITINERARY_MAX_DAYS: int = 30  # lama perjalanan maksimal
    ITINERARY_MAX_ITEMS: int = 50  # jadwal maksimal per itinerary
    ITINERARY_MAX_PER_USER: int = 50
    ITINERARY_MAX_PEOPLE: int = 100
    # Zona waktu lokal untuk "hari ini" (WIB = UTC+7). Dipakai validasi tanggal itinerary.
    LOCAL_UTC_OFFSET_HOURS: int = 7

    # --- Upload foto (SDD 6.3: cek MIME asli, maks. 2 MB, JPG/PNG/WebP, nama acak) ---
    STORAGE_BACKEND: str = "local"  # "local" = simpan di MEDIA_ROOT, dilayani di /media
    MEDIA_ROOT: str = "media"
    MEDIA_BASE_URL: str = "http://localhost:8000/media"  # harus http(s):// (constraint foto)
    UPLOAD_MAX_BYTES: int = 2 * 1024 * 1024
    DESTINATION_MAX_PHOTOS: int = 20
    BUSINESS_MAX_PHOTOS: int = 10
    BUSINESS_MAX_PRODUCTS: int = 100

    # --- Statistik anonim (SDD 5.5, 4.4) ---
    STATS_FLUSH_BATCH: int = 200  # antrean Redis dipindah ke database tiap 200 catatan
    KPI_MAX_DAYS: int = 90

    # --- Validasi input ---
    RATING_COMMENT_MAX_LENGTH: int = 1000
    BUSINESS_DESCRIPTION_MAX_LENGTH: int = 2000

    # --- Lain-lain ---
    TRUST_PROXY_HEADERS: bool = False  # True hanya kalau di belakang reverse proxy (nginx)
    CORS_ORIGINS: str = "*"  # isi alamat frontend, mis. http://localhost:3000

    @property
    def cors_origins(self) -> list[str]:
        if self.CORS_ORIGINS.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
