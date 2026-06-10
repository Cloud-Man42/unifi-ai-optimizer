"""Tests for FastAPI dependency lifecycle behavior."""

from app.config import Settings
from app.main import get_unifi_client


class LifecycleClient:
    source = "live"
    is_connected = False

    def __init__(self) -> None:
        self.logged_in = False
        self.logged_out = False

    def login(self) -> None:
        self.logged_in = True

    def logout(self) -> None:
        self.logged_out = True


def test_live_unifi_dependency_logs_in_and_out(monkeypatch):
    lifecycle_client = LifecycleClient()
    monkeypatch.setattr("app.main.create_unifi_client", lambda _settings: lifecycle_client)

    dependency = get_unifi_client(Settings(UNIFI_MOCK_MODE=False))
    yielded = next(dependency)

    assert yielded is lifecycle_client
    assert lifecycle_client.logged_in is True
    assert lifecycle_client.logged_out is False

    dependency.close()

    assert lifecycle_client.logged_out is True


def test_mock_unifi_dependency_does_not_call_login(monkeypatch):
    lifecycle_client = LifecycleClient()
    monkeypatch.setattr("app.main.create_unifi_client", lambda _settings: lifecycle_client)

    dependency = get_unifi_client(Settings(UNIFI_MOCK_MODE=True))
    yielded = next(dependency)
    dependency.close()

    assert yielded is lifecycle_client
    assert lifecycle_client.logged_in is False
    assert lifecycle_client.logged_out is False
