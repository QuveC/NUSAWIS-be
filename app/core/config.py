from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET_KEY = "change-this-secret-key-in-production"  # ml-ignore E02 penanda, app memberi peringatan kalau belum diganti


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "NUSAWIS API"
    API_V1_PREFIX: str = "/api/v1"
    DATABASE_URL: str = "sqlite:///./nusawis.db"
    REDIS_URL: str = "redis://localhost:6379/0"

    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "nusawis-api"
    JWT_AUDIENCE: str = "nusawis-client"
    SESSION_EXPIRE_MINUTES: int = 1440
    COOKIE_NAME: str = "access_token"
    COOKIE_SECURE: bool = True
    COOKIE_SAMESITE: str = "lax"
    BCRYPT_ROUNDS: int = 12

    LOGIN_RATE_LIMIT: int = 10
    LOGIN_RATE_WINDOW_SECONDS: int = 60
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_SECONDS: int = 900
    REDIS_FAIL_OPEN: bool = False

    USER_CACHE_TTL_SECONDS: int = 300
    SEARCH_CACHE_TTL_SECONDS: int = 300

    PAGE_SIZE: int = 20
    MAX_PAGE_SIZE: int = 50
    SEARCH_MAX_LENGTH: int = 100
    SEARCH_TS_CONFIG: str = "indonesian"
    TRIGRAM_THRESHOLD: float = 0.3
    TRIGRAM_WORD_THRESHOLD: float = 0.5
    CROWD_STALE_HOURS: float = 6
    CROWD_SEDANG_RATIO: float = 0.40
    CROWD_RAMAI_RATIO: float = 0.75

    VISITOR_MAX_PER_INPUT: int = 10_000
    VISITOR_STATS_MAX_DAYS: int = 31

    RECO_CACHE_TTL_SECONDS: int = 600
    RECO_DEFAULT_LIMIT: int = 10
    RECO_MAX_LIMIT: int = 20

    ITINERARY_MAX_DAYS: int = 30
    ITINERARY_MAX_ITEMS: int = 50
    ITINERARY_MAX_PER_USER: int = 50
    ITINERARY_MAX_PEOPLE: int = 100
    LOCAL_UTC_OFFSET_HOURS: int = 7

    STORAGE_BACKEND: str = "local"
    MEDIA_ROOT: str = "media"
    MEDIA_BASE_URL: str = "http://localhost:8000/media"
    UPLOAD_MAX_BYTES: int = 2 * 1024 * 1024
    DESTINATION_MAX_PHOTOS: int = 20
    BUSINESS_MAX_PHOTOS: int = 10
    BUSINESS_MAX_PRODUCTS: int = 100

    STATS_FLUSH_BATCH: int = 200
    KPI_MAX_DAYS: int = 90

    RATING_COMMENT_MAX_LENGTH: int = 1000
    BUSINESS_DESCRIPTION_MAX_LENGTH: int = 2000

    TRUST_PROXY_HEADERS: bool = False
    CORS_ORIGINS: str = "*"

    @property
    def cors_origins(self) -> list[str]:
        if self.CORS_ORIGINS.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
