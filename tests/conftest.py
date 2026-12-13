"""Fixtures: one isolated app (and SQLite file) per test function."""
from __future__ import annotations

import os

os.environ.setdefault("CRM_EVENT_SIGNING_SECRET", "test-signing-secret")
os.environ.setdefault("SAI_ASSESS_DAILY_LIMIT", "300")

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import build_engine, build_session_factory
from app.main import create_app
from app.models import Base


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
        db_path = (tmp_path / f"sai_test_{counter['n']}.db").as_posix()
        settings = Settings(
            database_url=f"sqlite:///{db_path}",
            event_signing_secret=secret,
            daily_limit=daily_limit,
            quota_timezone=timezone,
            bd_supervisor_id=supervisor,
        )
        application = create_app(settings)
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
