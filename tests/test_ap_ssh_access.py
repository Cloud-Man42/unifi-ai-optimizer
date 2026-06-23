"""Tests for AP SSH credential lookup and password change detection."""

import json

import pytest
from fastapi import HTTPException

from app.ap_ssh_access import (
    build_ap_ssh_inventory,
    detect_password_change,
    ensure_credentials_view_enabled,
    fetch_ap_ssh_inventory,
    normalize_mgmt_ssh_settings,
)
from app.config import Settings
from app.mock_data import MOCK_ACCESS_POINTS, MOCK_MGMT_SETTINGS
from app.models import DeviceState


def test_normalize_mgmt_ssh_settings_reads_unifi_fields():
    credentials = normalize_mgmt_ssh_settings(MOCK_MGMT_SETTINGS)

    assert credentials.ssh_enabled is True
    assert credentials.password_auth_enabled is True
    assert credentials.username == "ubnt"
    assert credentials.password == "mock-device-ssh-password"
    assert credentials.password_available is True
    assert credentials.password_hash is not None


def test_normalize_mgmt_ssh_settings_rejects_masked_password():
    credentials = normalize_mgmt_ssh_settings(
        {
            "x_ssh_enabled": True,
            "x_ssh_username": "admin",
            "x_ssh_password": "********",
            "x_ssh_sha512passwd": "hash-value",
        }
    )

    assert credentials.username == "admin"
    assert credentials.password is None
    assert credentials.password_available is False
    assert credentials.password_hash == "hash-value"


def test_detect_password_change():
    assert detect_password_change(None, "hash-a") is False
    assert detect_password_change("hash-a", "hash-a") is False
    assert detect_password_change("hash-a", "hash-b") is True


def test_build_ap_ssh_inventory_tracks_password_change(tmp_path):
    settings = Settings(
        CREDENTIALS_VIEW_ENABLED=True,
        AP_SSH_STATE_PATH=tmp_path / "ap_ssh_state.json",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
    )
    changed = build_ap_ssh_inventory(
        "default",
        "default",
        "mock",
        MOCK_ACCESS_POINTS[:2],
        MOCK_MGMT_SETTINGS,
        settings,
        include_secrets=True,
    )
    assert changed.password_changed_since_last is False
    assert changed.items[0].ip == "10.250.0.101"
    assert changed.items[0].ssh_username == "ubnt"
    assert changed.site_credentials.password == "mock-device-ssh-password"

    updated_mgmt = dict(MOCK_MGMT_SETTINGS)
    updated_mgmt["x_ssh_sha512passwd"] = "different-hash"
    changed_again = build_ap_ssh_inventory(
        "default",
        "default",
        "mock",
        MOCK_ACCESS_POINTS[:2],
        updated_mgmt,
        settings,
        include_secrets=True,
    )
    assert changed_again.password_changed_since_last is True


def test_ensure_credentials_view_enabled_blocks_when_disabled():
    settings = Settings(CREDENTIALS_VIEW_ENABLED=False)

    with pytest.raises(HTTPException) as exc:
        ensure_credentials_view_enabled(settings)

    assert exc.value.status_code == 403


def test_fetch_ap_ssh_inventory_requires_view_flag(tmp_path):
    settings = Settings(
        CREDENTIALS_VIEW_ENABLED=False,
        AP_SSH_STATE_PATH=tmp_path / "ap_ssh_state.json",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
    )

    with pytest.raises(HTTPException) as exc:
        fetch_ap_ssh_inventory(
            "default",
            "default",
            "mock",
            MOCK_ACCESS_POINTS[:1],
            MOCK_MGMT_SETTINGS,
            settings,
        )

    assert exc.value.status_code == 403


def test_audit_log_does_not_store_password(tmp_path):
    settings = Settings(
        CREDENTIALS_VIEW_ENABLED=True,
        AP_SSH_STATE_PATH=tmp_path / "ap_ssh_state.json",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
    )
    build_ap_ssh_inventory(
        "default",
        "default",
        "mock",
        MOCK_ACCESS_POINTS[:1],
        MOCK_MGMT_SETTINGS,
        settings,
        include_secrets=True,
    )

    audit = json.loads(settings.action_audit_path.read_text(encoding="utf-8"))
    assert audit[-1]["event"] == "ssh_credentials_refreshed"
    assert "password" not in json.dumps(audit).lower()
