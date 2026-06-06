from __future__ import annotations

import os
from unittest.mock import patch

import fakeredis
import pytest
from fastapi.testclient import TestClient

from tests.fixtures import empty_registry, registry  # noqa: F401 — re-exported for pytest discovery


@pytest.fixture(autouse=True)
def set_api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


@pytest.fixture
def fake_redis_server():
    return fakeredis.FakeRedis(decode_responses=False)


@pytest.fixture
def test_client(fake_redis_server):
    from app.session import SessionManager

    with patch("redis.from_url", return_value=fake_redis_server):
        import app.main as main_module

        main_module.session_manager = SessionManager.__new__(SessionManager)
        main_module.session_manager._redis = fake_redis_server

        from fastapi.testclient import TestClient as TC
        client = TC(main_module.app)
        yield client
