"""Pytest fixtures: one isolated app per test function.

Database selection:
- SAI_DATABASE_URL unset: every app gets its own temporary SQLite file (the
  original default path, unchanged).
- SAI_DATABASE_URL set: the suite runs against that PostgreSQL 16 database.
  The schema must already exist from `alembic upgrade head`; each test starts
  from the migrated schema with all business tables truncated.
"""
from __future__ import annotations

import os

os.environ.setdefault("CRM_EVENT_SIGNING_SECRET", "test-signing-secret")
os.environ.setdefault("SAI_ASSESS_DAILY_LIMIT", "300")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.db import build_engine
from app.main import create_app
from app.models import Base

# Read once at import: conftest must not be fooled by later monkeypatching.
EXTERNAL_DATABASE_URL = os.getenv("SAI_DATABASE_URL", "").strip()


def _business_tables_sql() -> str:
    return ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)


def _truncate_business_tables(engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(f"TRUNCATE TABLE {_business_tables_sql()} RESTART IDENTITY CASCADE")
        )


def pytest_report_header(config):
    if not EXTERNAL_DATABASE_URL:
        return "database: sqlite (temporary file per test; SAI_DATABASE_URL not set)"
    engine = build_engine(EXTERNAL_DATABASE_URL)
    try:
        with engine.connect() as connection:
            server_version = connection.execute(text("SELECT version()")).scalar_one()
            database = connection.execute(text("SELECT current_database()")).scalar_one()
            try:
                revision = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one_or_none()
            except Exception:
                revision = "missing (run alembic upgrade head first)"
    finally:
        engine.dispose()
    return (
        "database: postgresql via SAI_DATABASE_URL "
        f"database={database} alembic_revision={revision} server={server_version}"
    )


@pytest.fixture(scope="session", autouse=True)
def pg_engine():
    """Validate and expose the external PostgreSQL 16 engine, or None on SQLite."""
    if not EXTERNAL_DATABASE_URL:
        yield None
        return
    engine = build_engine(EXTERNAL_DATABASE_URL)
    try:
        with engine.connect() as connection:
            server_version = connection.execute(text("SELECT version()")).scalar_one()
            database = connection.execute(text("SELECT current_database()")).scalar_one()
            if not server_version.startswith("PostgreSQL 16"):
                pytest.exit(
                    f"SAI_DATABASE_URL must point at PostgreSQL 16, got: {server_version}",
                    returncode=1,
                )
            try:
                revision = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one_or_none()
            except Exception:
                revision = None
    except Exception:
        engine.dispose()
        raise
    if revision is None:
        engine.dispose()
        pytest.exit(
            "SAI_DATABASE_URL is set but alembic_version is missing; "
            "run `python -m alembic upgrade head` against it first.",
            returncode=1,
        )
    print(
        f"\n[database] PG mode: database={database} revision={revision} "
        f"server={server_version}"
    )
    yield engine
    _truncate_business_tables(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_pg_database(pg_engine):
    """PostgreSQL mode: every test starts from empty business tables."""
    if pg_engine is not None:
        _truncate_business_tables(pg_engine)
    yield


@pytest.fixture()
def app_factory(tmp_path):
    applications = []
    counter = {"n": 0}

    def _factory(
        daily_limit: int = 300,
        secret: str = "test-signing-secret",
        timezone: str = "Asia/Shanghai",
        supervisor=None,
    ):
        counter["n"] += 1
        if EXTERNAL_DATABASE_URL:
            database_url = EXTERNAL_DATABASE_URL
        else:
            db_path = (tmp_path / f"sai_test_{counter['n']}.db").as_posix()
            database_url = f"sqlite:///{db_path}"
        settings = Settings(
            database_url=database_url,
            event_signing_secret=secret,
            daily_limit=daily_limit,
            quota_timezone=timezone,
            bd_supervisor_id=supervisor,
        )
        application = create_app(settings)
        if not EXTERNAL_DATABASE_URL:
            Base.metadata.create_all(application.state.engine)
        applications.append(application)
        return application

    yield _factory
    for application in applications:
        application.state.engine.dispose()


@pytest.fixture()
def app(app_factory):
    return app_factory()


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client
