import os
import subprocess
import uuid
from urllib.parse import urlsplit

import pytest

from job_finder.storage import JobStore


@pytest.fixture(autouse=True)
def no_real_database(monkeypatch):
    """JobStore prefers this address over the file a test gives it."""
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture
def new_postgres():
    """Makes empty databases on the throwaway server TEST_POSTGRES_URL names (tests.yml), and drops them again."""
    server = os.environ.get("TEST_POSTGRES_URL")
    if not server:
        pytest.skip("needs a Postgres server: TEST_POSTGRES_URL")
    psycopg2 = pytest.importorskip("psycopg2")
    names = []

    def run(sql):
        conn = psycopg2.connect(server)
        conn.autocommit = True  # databases aren't made or dropped inside a transaction
        try:
            conn.cursor().execute(sql)
        finally:
            conn.close()

    def make():
        names.append(f"joffers_test_{uuid.uuid4().hex}")
        run(f"CREATE DATABASE {names[-1]}")
        return urlsplit(server)._replace(path=f"/{names[-1]}").geturl()

    yield make
    for name in names:
        run(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture(autouse=True)
def on_postgres(monkeypatch, request):
    """With TEST_POSTGRES_URL set, every database file a test names is a Postgres database, as in production."""
    if not os.environ.get("TEST_POSTGRES_URL"):
        return
    make, addresses, init = request.getfixturevalue("new_postgres"), {}, JobStore.__init__

    def on_server(self, path="jobs.db", database_url=None):
        if not database_url and str(path) not in addresses:
            addresses[str(path)] = make()
        init(self, path, database_url or addresses[str(path)])

    monkeypatch.setattr(JobStore, "__init__", on_server)


@pytest.fixture(autouse=True)
def no_real_claude(monkeypatch):
    """A test that forgets its stand-in must fail, not send a prompt to whoever is signed in."""
    real = subprocess.run

    def run(command, *args, **kwargs):
        assert command[0] != "claude", "a test tried to call the real Claude Code CLI"
        return real(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
