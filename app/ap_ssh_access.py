"""Site-wide AP SSH credential lookup and password change detection."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status

from app.config import Settings
from app.models import (
    AccessPoint,
    ApSshAccessItem,
    ApSshAccessStatus,
    ApSshInventoryResponse,
    SiteSshCredentials,
)

logger = logging.getLogger(__name__)

MASKED_PASSWORDS = {"", "*", "********", "**********"}


def _pick_field(raw: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in raw and raw[key] is not None:
            return raw[key]
    return None


def _is_password_available(password: Any) -> bool:
    if password is None:
        return False
    text = str(password).strip()
    return bool(text) and text not in MASKED_PASSWORDS


def normalize_mgmt_ssh_settings(raw: dict[str, Any]) -> SiteSshCredentials:
    ssh_enabled = bool(_pick_field(raw, "x_ssh_enabled", "ssh_enabled") or False)
    password_auth_enabled = bool(
        _pick_field(raw, "x_ssh_auth_password_enabled", "ssh_auth_password_enabled") or False
    )
    username = _pick_field(raw, "x_ssh_username", "ssh_username")
    password = _pick_field(raw, "x_ssh_password", "ssh_password")
    password_hash = _pick_field(raw, "x_ssh_sha512passwd", "ssh_sha512passwd")
    password_available = _is_password_available(password)

    return SiteSshCredentials(
        ssh_enabled=ssh_enabled,
        password_auth_enabled=password_auth_enabled,
        username=str(username) if username else None,
        password=str(password) if password_available else None,
        password_available=password_available,
        password_hash=str(password_hash) if password_hash else None,
        fetched_at=datetime.now(),
    )


def detect_password_change(previous_hash: str | None, current_hash: str | None) -> bool:
    if not current_hash:
        return False
    if not previous_hash:
        return False
    return previous_hash != current_hash


def _load_state(settings: Settings) -> dict[str, Any]:
    path = settings.ap_ssh_state_path
    if not path.exists():
        return {"controllers": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"controllers": {}}
    if not isinstance(payload, dict):
        return {"controllers": {}}
    controllers = payload.get("controllers")
    if not isinstance(controllers, dict):
        payload["controllers"] = {}
    return payload


def _save_state(settings: Settings, payload: dict[str, Any]) -> None:
    path = settings.ap_ssh_state_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _update_controller_state(
    settings: Settings,
    controller_id: str,
    site_credentials: SiteSshCredentials,
) -> bool:
    state = _load_state(settings)
    controllers = state.setdefault("controllers", {})
    previous = controllers.get(controller_id, {})
    previous_hash = previous.get("password_hash") if isinstance(previous, dict) else None
    password_changed = detect_password_change(previous_hash, site_credentials.password_hash)

    controllers[controller_id] = {
        "password_hash": site_credentials.password_hash,
        "fetched_at": site_credentials.fetched_at.isoformat(),
    }
    _save_state(settings, state)
    return password_changed


def _audit_credentials_refresh(settings: Settings, controller_id: str) -> None:
    audit_path = settings.action_audit_path
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "event": "ssh_credentials_refreshed",
        "controller_id": controller_id,
        "timestamp": datetime.now().isoformat(),
    }
    existing: list[dict[str, Any]] = []
    if audit_path.exists():
        try:
            loaded = json.loads(audit_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = []
    existing.append(entry)
    audit_path.write_text(json.dumps(existing[-200:], indent=2), encoding="utf-8")


def build_ap_ssh_inventory(
    controller_id: str,
    site: str,
    source: str,
    aps: list[AccessPoint],
    mgmt_raw: dict[str, Any],
    settings: Settings,
    *,
    include_secrets: bool,
) -> ApSshInventoryResponse:
    site_credentials = normalize_mgmt_ssh_settings(mgmt_raw)
    password_changed = _update_controller_state(settings, controller_id, site_credentials)
    _audit_credentials_refresh(settings, controller_id)

    items: list[ApSshAccessItem] = []
    for ap in aps:
        password = site_credentials.password if include_secrets else None
        items.append(
            ApSshAccessItem(
                mac=ap.mac,
                name=ap.name,
                model=ap.model,
                state=ap.state,
                ip=ap.ip,
                ssh_username=site_credentials.username,
                ssh_password=password,
                password_available=site_credentials.password_available,
                ssh_enabled=site_credentials.ssh_enabled,
            )
        )

    public_site_credentials = site_credentials.model_copy(
        update={"password": site_credentials.password if include_secrets else None}
    )

    return ApSshInventoryResponse(
        controller_id=controller_id,
        site=site,
        source=source,
        credentials_view_enabled=include_secrets,
        site_credentials=public_site_credentials,
        items=items,
        password_changed_since_last=password_changed,
    )


def build_ap_ssh_status(
    controller_id: str,
    site: str,
    site_credentials: SiteSshCredentials,
    settings: Settings,
    *,
    credentials_view_enabled: bool,
) -> ApSshAccessStatus:
    state = _load_state(settings)
    previous = state.get("controllers", {}).get(controller_id, {})
    previous_hash = previous.get("password_hash") if isinstance(previous, dict) else None
    password_changed = detect_password_change(previous_hash, site_credentials.password_hash)
    last_fetch_raw = previous.get("fetched_at") if isinstance(previous, dict) else None
    last_fetch_at = None
    if last_fetch_raw:
        try:
            last_fetch_at = datetime.fromisoformat(str(last_fetch_raw))
        except ValueError:
            last_fetch_at = None

    return ApSshAccessStatus(
        controller_id=controller_id,
        site=site,
        credentials_view_enabled=credentials_view_enabled,
        ssh_enabled=site_credentials.ssh_enabled,
        password_available=site_credentials.password_available,
        password_changed_since_last=password_changed,
        username=site_credentials.username,
        last_fetch_at=last_fetch_at or site_credentials.fetched_at,
        password_hash_present=bool(site_credentials.password_hash),
        lookup_error=site_credentials.lookup_error,
    )


def ensure_credentials_view_enabled(settings: Settings) -> None:
    if not settings.credentials_view_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "SSH credential viewing is disabled. Set CREDENTIALS_VIEW_ENABLED=true "
                "on the server to view device SSH credentials."
            ),
        )


def fetch_ap_ssh_inventory(
    controller_id: str,
    site: str,
    source: str,
    aps: list[AccessPoint],
    mgmt_raw: dict[str, Any],
    settings: Settings,
) -> ApSshInventoryResponse:
    ensure_credentials_view_enabled(settings)
    return build_ap_ssh_inventory(
        controller_id,
        site,
        source,
        aps,
        mgmt_raw,
        settings,
        include_secrets=True,
    )


def fetch_ap_ssh_status_from_mgmt(
    controller_id: str,
    site: str,
    mgmt_raw: dict[str, Any],
    settings: Settings,
) -> ApSshAccessStatus:
    site_credentials = normalize_mgmt_ssh_settings(mgmt_raw)
    return build_ap_ssh_status(
        controller_id,
        site,
        site_credentials,
        settings,
        credentials_view_enabled=settings.credentials_view_enabled,
    )
