"""Fixture test: database SQLite di memori + Redis palsu (fakeredis).

Setiap test mendapat database & Redis kosong, jadi test tidak saling memengaruhi.
"""

import os

# Harus diset sebelum app di-import (settings dibaca saat import).
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["BCRYPT_ROUNDS"] = "4"  # hash cepat supaya test tidak lambat
os.environ["SECRET_KEY"] = "test-secret-key-yang-cukup-panjang-untuk-hs256-0123456789"
os.environ["COOKIE_SECURE"] = "false"  # TestClient memakai http://, bukan https://

import fakeredis  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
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


@pytest.fixture()
def db_session():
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
