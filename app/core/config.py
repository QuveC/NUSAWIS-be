"""Semua pengaturan aplikasi. Nilai bisa ditimpa lewat file .env atau environment variable."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET_KEY = "change-this-secret-key-in-production"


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
