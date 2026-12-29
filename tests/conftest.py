import os
import tempfile

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["SECRET_KEY"] = "test-secret-key-yang-cukup-panjang-untuk-hs256-0123456789"
os.environ["COOKIE_SECURE"] = "false"
os.environ["MEDIA_ROOT"] = tempfile.mkdtemp(prefix="nusawis-media-")
os.environ["MEDIA_BASE_URL"] = "http://testserver/media"

import fakeredis  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.api.deps import get_db  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.core.redis import set_redis_client  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def redis_client():
    client = fakeredis.FakeRedis(decode_responses=True)
    set_redis_client(client)
    yield client
    client.flushall()
    set_redis_client(None)


TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

_SEARCH_VECTOR = """
ALTER TABLE destinations DROP COLUMN search_vector;
ALTER TABLE destinations ADD COLUMN search_vector tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('indonesian', coalesce(name, '')), 'A') ||
    setweight(to_tsvector('indonesian', coalesce(description, '')), 'B')
) STORED;
"""


@pytest.fixture(scope="session")
def pg_engine():
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(text(_SEARCH_VECTOR))
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _postgres_session(request):
    engine = request.getfixturevalue("pg_engine")
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        yield db
    finally:
        db.rollback()
        db.close()
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        with engine.begin() as conn:
            conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture()
def db_session(request):
    if TEST_DATABASE_URL:
        yield from _postgres_session(request)
        return
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session, redis_client):
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
