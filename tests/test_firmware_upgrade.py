"""Tests for firmware inventory evaluation, bulk upgrades, and auto-upgrade mode."""

import json

import pytest
from fastapi import HTTPException

from app.actions import ActionStore
from app.config import Settings
from app.firmware_upgrade import (
    AutoUpgradeService,
    build_firmware_inventory,
    evaluate_ap_firmware,
    upgrade_access_points,
)
from app.mock_data import MOCK_ACCESS_POINTS
from app.models import AccessPoint, DeviceState, FirmwareUpgradeState
from app.unifi_client import MockUniFiClient


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        UNIFI_MOCK_MODE=True,
        ACTIONS_ENABLED=True,
        ACTIONS_REQUIRE_APPROVAL=True,
        BACKUP_DIR=tmp_path / "backups",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
        FIRMWARE_CACHE_DIR=tmp_path / "firmware",
        AUTO_UPGRADE_STATE_PATH=tmp_path / "auto_upgrade.json",
        FIRMWARE_UPGRADE_TIMEOUT_SECONDS=30,
        FIRMWARE_UPGRADE_POLL_SECONDS=5,
    )


def test_evaluate_ap_firmware_marks_stale_ap_as_upgrade_available(settings):
    ap = next(item for item in MOCK_ACCESS_POINTS if item.name == "AP-Warehouse")

    item = evaluate_ap_firmware(ap, settings)

    assert item.upgrade_state == FirmwareUpgradeState.UPGRADE_AVAILABLE
    assert item.can_upgrade is True
    assert item.latest_firmware == "7.0.80"
    assert item.is_stale is True


def test_evaluate_ap_firmware_marks_current_ap_as_up_to_date(settings):
    ap = next(item for item in MOCK_ACCESS_POINTS if item.name == "AP-Lobby")

    item = evaluate_ap_firmware(ap, settings)

    assert item.upgrade_state == FirmwareUpgradeState.UP_TO_DATE
    assert item.can_upgrade is False
    assert item.is_stale is False


def test_evaluate_ap_firmware_marks_offline_ap(settings):
    ap = AccessPoint(
        mac="aa:bb:cc:11:22:99",
        name="AP-Offline",
        model="U6-Pro",
        state=DeviceState.OFFLINE,
        firmware="6.5.55",
        platform_code="UAP6",
    )

    item = evaluate_ap_firmware(ap, settings)

    assert item.upgrade_state == FirmwareUpgradeState.OFFLINE
    assert item.can_upgrade is False


def test_evaluate_ap_firmware_marks_unknown_model(settings):
    ap = AccessPoint(
        mac="aa:bb:cc:11:22:98",
        name="AP-Mystery",
        model="Mystery-AP",
        state=DeviceState.CONNECTED,
        firmware="1.0.0",
        platform_code=None,
    )

    item = evaluate_ap_firmware(ap, settings)

    assert item.upgrade_state == FirmwareUpgradeState.UNKNOWN_MODEL
    assert item.can_upgrade is False


def test_build_firmware_inventory_counts_upgrade_available(settings):
    inventory = build_firmware_inventory("default", MOCK_ACCESS_POINTS, settings, "mock")

    assert inventory.controller_id == "default"
    assert inventory.upgrade_available_count >= 1
    assert any(item.name == "AP-Warehouse" and item.can_upgrade for item in inventory.items)


def test_upgrade_access_points_rejects_when_actions_disabled(tmp_path):
    from app.controllers import ControllerStore

    store = ActionStore()
    settings = Settings(
        UNIFI_MOCK_MODE=True,
        ACTIONS_ENABLED=False,
        FIRMWARE_CACHE_DIR=tmp_path / "firmware",
    )
    controller_store = ControllerStore(settings)
    client = MockUniFiClient(settings)

    with pytest.raises(HTTPException) as exc:
        upgrade_access_points(
            "default",
            ["aa:bb:cc:11:22:03"],
            controller_store,
            settings,
            store,
            approved_by="tester",
            client=client,
            close_settings=settings,
        )

    assert exc.value.status_code == 403


def test_upgrade_access_points_upgrades_eligible_ap(settings, monkeypatch):
    from app.controllers import ControllerStore

    store = ActionStore()
    controller_store = ControllerStore(settings)
    client = MockUniFiClient(settings)
    monkeypatch.setattr(
        store,
        "_poll_firmware_upgrade",
        lambda *_args, **_kwargs: {
            "status": "completed",
            "firmware": "7.0.80",
            "target_firmware": "7.0.80",
        },
    )

    result = upgrade_access_points(
        "default",
        ["aa:bb:cc:11:22:03"],
        controller_store,
        settings,
        store,
        approved_by="web-ui",
        client=client,
        close_settings=settings,
    )

    assert result.requested == 1
    assert result.succeeded == 1
    assert result.results[0].status == "executed"
    assert result.results[0].name == "AP-Warehouse"


def test_auto_upgrade_service_persists_enabled_state(settings):
    service = AutoUpgradeService()

    status = service.set_enabled(settings, True)

    assert status.enabled is True
    payload = json.loads(settings.auto_upgrade_state_path.read_text(encoding="utf-8"))
    assert payload["enabled"] is True


def test_auto_upgrade_run_once_requires_actions_enabled(settings):
    from app.controllers import ControllerStore

    service = AutoUpgradeService()
    service.set_enabled(settings, True)
    settings = settings.model_copy(update={"actions_enabled": False})
    store = ControllerStore(settings)

    with pytest.raises(HTTPException) as exc:
        service.run_once(store, settings, ActionStore())

    assert exc.value.status_code == 503
