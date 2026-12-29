"""All data used here lives in temporary files or an isolated PostgreSQL schema."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend import app as backend
from backend.store import Store
from edge.local import Local
from run import build


@pytest.fixture(scope="session", autouse=True)
def native():
    build()


@pytest.fixture(params=["sqlite"] + (["postgres"] if os.getenv("TEST_DATABASE_URL") else []))
def store(request, tmp_path):
    if request.param == "sqlite":
        yield Store(tmp_path / "history.sqlite", url="")
        return
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    name = "relay_test_" + uuid4().hex
    db = os.environ["TEST_DATABASE_URL"]
    with psycopg.connect(db, autocommit=True) as c:
        c.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        try:
            yield Store(url=make_conninfo(db, options=f"-c search_path={name}"))
        finally:
            c.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


@pytest.fixture
def local(tmp_path):
    return Local(tmp_path / "edge.sqlite")


@pytest.fixture
def client(store, local, monkeypatch):
    monkeypatch.setattr(backend, "Store", lambda: store)
    monkeypatch.setattr(backend, "Local", lambda: local)
    with TestClient(backend.app) as app:
        yield app
