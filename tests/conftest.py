"""Shared pytest fixtures for isolated FastAPI tests."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

os.environ["UNIFI_MOCK_MODE"] = "true"
os.environ["UNIFI_USERNAME"] = ""
os.environ["UNIFI_PASSWORD"] = ""
os.environ["UNIFI_BASE_URL"] = "https://192.168.1.1:8443"
os.environ["ACTIONS_ENABLED"] = "false"
os.environ["ACTIONS_REQUIRE_APPROVAL"] = "true"
os.environ["AI_ENABLED"] = "false"
os.environ["AI_PROVIDER"] = "ollama"
os.environ["AI_BASE_URL"] = "http://localhost:11434"
os.environ["AI_MODEL"] = "qwen2.5:0.5b-instruct"
os.environ["AI_WATCH_ENABLED"] = "false"
os.environ["MONITORING_ENABLED"] = "false"

from app.actions import action_store
from app.ai_watch import ai_watch_service
from app.config import get_settings
from app.main import app
from app.monitoring import monitoring_service


@pytest.fixture(autouse=True)
def reset_app_state(tmp_path) -> Iterator[None]:
    """Keep dependency overrides and in-memory action data from leaking between tests."""
    os.environ["CONTROLLER_STORE_PATH"] = str(tmp_path / "controllers.json")
    os.environ["ACTION_AUDIT_PATH"] = str(tmp_path / "action_audit.json")
    os.environ["BACKUP_DIR"] = str(tmp_path / "backups")
    os.environ["MONITORING_HISTORY_PATH"] = str(tmp_path / "monitoring_history.json")
    os.environ["AI_WATCH_HISTORY_PATH"] = str(tmp_path / "ai_watch_history.json")
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    app.state.unifi_client = None
    action_store._proposals.clear()
    action_store._recommendations.clear()
    monitoring_service._store._controllers.clear()
    monitoring_service._store._last_poll_at = None
    monitoring_service._store.configure(get_settings())
    ai_watch_service._store._controllers.clear()
    ai_watch_service._store._last_eval_at = None
    ai_watch_service._store.configure(get_settings())
    yield
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    app.state.unifi_client = None
    action_store._proposals.clear()
    action_store._recommendations.clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
