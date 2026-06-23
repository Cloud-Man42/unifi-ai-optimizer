"""Firmware inventory evaluation, bulk upgrades, and optional auto-upgrade loop."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status

from app.actions import ActionStore
from app.config import Settings
from app.controllers import ControllerStore, DEFAULT_CONTROLLER_ID
from app.firmware_catalog import FirmwareCatalogError, get_firmware_catalog
from app.firmware_utils import compare_firmware
from app.models import (
    AccessPoint,
    ActionExecuteResponse,
    ApFirmwareInventoryItem,
    BulkFirmwareUpgradeResponse,
    DeviceState,
    FirmwareInventoryResponse,
    FirmwareUpgradeItemResult,
    FirmwareUpgradeState,
    AutoUpgradeStatus,
    Recommendation,
    RiskLevel,
    Severity,
)
from app.unifi_client import UniFiClientProtocol, UniFiError, create_unifi_client

logger = logging.getLogger(__name__)


def evaluate_ap_firmware(ap: AccessPoint, settings: Settings) -> ApFirmwareInventoryItem:
    installed = ap.firmware
    latest_firmware: str | None = None
    download_url: str | None = None
    lookup_error: str | None = None
    is_stale = False
    upgrade_state = FirmwareUpgradeState.UNSUPPORTED
    can_upgrade = False

    if ap.state != DeviceState.CONNECTED:
        return ApFirmwareInventoryItem(
            mac=ap.mac,
            name=ap.name,
            model=ap.model,
            state=ap.state,
            platform_code=ap.platform_code,
            installed_firmware=installed,
            ip=ap.ip,
            latest_firmware=None,
            download_url=None,
            is_stale=False,
            lookup_error=None,
            upgrade_state=FirmwareUpgradeState.OFFLINE,
            can_upgrade=False,
        )

    if not ap.platform_code:
        return ApFirmwareInventoryItem(
            mac=ap.mac,
            name=ap.name,
            model=ap.model,
            state=ap.state,
            platform_code=None,
            installed_firmware=installed,
            ip=ap.ip,
            latest_firmware=None,
            download_url=None,
            is_stale=False,
            lookup_error="No platform mapping for model",
            upgrade_state=FirmwareUpgradeState.UNKNOWN_MODEL,
            can_upgrade=False,
        )

    catalog = get_firmware_catalog(settings)
    try:
        release = catalog.get_latest(ap.platform_code)
        latest_firmware = release.version
        download_url = release.download_url
        is_stale = compare_firmware(installed, latest_firmware) < 0
    except FirmwareCatalogError as exc:
        lookup_error = str(exc)
        is_stale, latest_firmware = catalog.is_stale(installed, ap.platform_code)

    if is_stale and download_url:
        upgrade_state = FirmwareUpgradeState.UPGRADE_AVAILABLE
        can_upgrade = True
    elif is_stale:
        upgrade_state = FirmwareUpgradeState.UNSUPPORTED
    else:
        upgrade_state = FirmwareUpgradeState.UP_TO_DATE

    return ApFirmwareInventoryItem(
        mac=ap.mac,
        name=ap.name,
        model=ap.model,
        state=ap.state,
        platform_code=ap.platform_code,
        installed_firmware=installed,
        ip=ap.ip,
        latest_firmware=latest_firmware,
        download_url=download_url,
        is_stale=is_stale,
        lookup_error=lookup_error,
        upgrade_state=upgrade_state,
        can_upgrade=can_upgrade,
    )


def build_firmware_inventory(
    controller_id: str,
    aps: list[AccessPoint],
    settings: Settings,
    source: str,
) -> FirmwareInventoryResponse:
    items = [evaluate_ap_firmware(ap, settings) for ap in aps]
    upgrade_available_count = sum(1 for item in items if item.can_upgrade)
    return FirmwareInventoryResponse(
        controller_id=controller_id,
        source=source,
        items=items,
        upgrade_available_count=upgrade_available_count,
    )


def build_upgrade_params(item: ApFirmwareInventoryItem) -> dict[str, Any]:
    if not item.can_upgrade or not item.download_url or not item.latest_firmware:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"AP {item.name} is not eligible for automated firmware upgrade",
        )
    return {
        "mac": item.mac,
        "model": item.model,
        "platform_code": item.platform_code,
        "firmware": item.installed_firmware,
        "installed_firmware": item.installed_firmware,
        "latest_firmware": item.latest_firmware,
        "download_url": item.download_url,
    }


def _client_for_controller(
    controller_id: str,
    store: ControllerStore,
    default_client: UniFiClientProtocol | None = None,
) -> tuple[UniFiClientProtocol, Settings | None]:
    if controller_id == DEFAULT_CONTROLLER_ID and default_client is not None:
        return default_client, None
    settings = store.settings_for(controller_id)
    client = create_unifi_client(settings)
    if not settings.unifi_mock_mode:
        client.login()
    return client, settings


def _close_client(client: UniFiClientProtocol, settings: Settings | None) -> None:
    if settings is not None and not settings.unifi_mock_mode:
        try:
            client.logout()
        except UniFiError:
            pass


def upgrade_access_points(
    controller_id: str,
    macs: list[str],
    store: ControllerStore,
    settings: Settings,
    action_store: ActionStore,
    approved_by: str,
    default_client: UniFiClientProtocol | None = None,
    client: UniFiClientProtocol | None = None,
    close_settings: Settings | None = None,
) -> BulkFirmwareUpgradeResponse:
    if not settings.actions_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Write actions are disabled. Set ACTIONS_ENABLED=true to upgrade firmware.",
        )

    normalized_macs = {mac.lower(): mac for mac in macs}
    owns_client = client is None
    results: list[FirmwareUpgradeItemResult] = []

    try:
        if owns_client:
            client, close_settings = _client_for_controller(controller_id, store, default_client)
        assert client is not None
        inventory = build_firmware_inventory(
            controller_id,
            client.get_access_points(),
            settings,
            client.source,
        )
        by_mac = {item.mac.lower(): item for item in inventory.items}

        for requested_mac in normalized_macs.values():
            item = by_mac.get(requested_mac.lower())
            if item is None:
                results.append(
                    FirmwareUpgradeItemResult(
                        mac=requested_mac,
                        name=requested_mac,
                        status="failed",
                        message="Access point not found on controller",
                    )
                )
                continue
            try:
                response = action_store.upgrade_ap_firmware_direct(
                    controller_id=controller_id,
                    item=item,
                    settings=settings,
                    client=client,
                    approved_by=approved_by,
                )
                results.append(
                    FirmwareUpgradeItemResult(
                        mac=item.mac,
                        name=item.name,
                        status="executed",
                        message=response.message,
                        proposal_id=response.proposal_id,
                    )
                )
            except HTTPException as exc:
                results.append(
                    FirmwareUpgradeItemResult(
                        mac=item.mac,
                        name=item.name,
                        status="failed",
                        message=str(exc.detail),
                    )
                )
            except (UniFiError, FirmwareCatalogError) as exc:
                results.append(
                    FirmwareUpgradeItemResult(
                        mac=item.mac,
                        name=item.name,
                        status="failed",
                        message=str(exc),
                    )
                )
    finally:
        if owns_client and client is not None:
            _close_client(client, close_settings)

    succeeded = sum(1 for result in results if result.status == "executed")
    failed = len(results) - succeeded
    return BulkFirmwareUpgradeResponse(
        controller_id=controller_id,
        requested=len(macs),
        succeeded=succeeded,
        failed=failed,
        results=results,
    )


class AutoUpgradeService:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._enabled = False
        self._last_run_at: datetime | None = None
        self._next_run_at: datetime | None = None
        self._last_result: BulkFirmwareUpgradeResponse | None = None
        self._last_error: str | None = None
        self._default_client: UniFiClientProtocol | None = None

    def set_default_client(self, client: UniFiClientProtocol | None) -> None:
        self._default_client = client

    def _load_state(self, settings: Settings) -> None:
        path = settings.auto_upgrade_state_path
        if not path.exists():
            self._enabled = settings.auto_upgrade_enabled
            return
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            self._enabled = bool(payload.get("enabled", settings.auto_upgrade_enabled))
        except (OSError, json.JSONDecodeError):
            self._enabled = settings.auto_upgrade_enabled

    def _save_state(self, settings: Settings) -> None:
        path = settings.auto_upgrade_state_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "enabled": self._enabled,
                    "updated_at": datetime.now().isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def set_enabled(self, settings: Settings, enabled: bool) -> AutoUpgradeStatus:
        self._enabled = enabled
        self._save_state(settings)
        return self.status(settings)

    def status(self, settings: Settings) -> AutoUpgradeStatus:
        self._load_state(settings)
        return AutoUpgradeStatus(
            enabled=self._enabled,
            active=self._task is not None and not self._task.done(),
            interval_seconds=settings.auto_upgrade_interval_seconds,
            actions_enabled=settings.actions_enabled,
            last_run_at=self._last_run_at,
            next_run_at=self._next_run_at,
            last_result=self._last_result,
            last_error=self._last_error,
        )

    def is_active(self, settings: Settings) -> bool:
        self._load_state(settings)
        return self._enabled and settings.actions_enabled

    async def start(self, settings: Settings | None = None) -> None:
        settings = settings or Settings()
        self._load_state(settings)
        if not self._enabled:
            return
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._loop(settings))
        logger.info("Auto firmware upgrade loop started")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
        logger.info("Auto firmware upgrade loop stopped")

    def run_once(
        self,
        store: ControllerStore,
        settings: Settings,
        action_store: ActionStore,
    ) -> BulkFirmwareUpgradeResponse | None:
        if not self.is_active(settings):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Auto upgrade requires AUTO_UPGRADE_ENABLED=true and ACTIONS_ENABLED=true",
            )
        return self._run_cycle(store, settings, action_store)

    def _run_cycle(
        self,
        store: ControllerStore,
        settings: Settings,
        action_store: ActionStore,
    ) -> BulkFirmwareUpgradeResponse | None:
        self._last_run_at = datetime.now()
        self._next_run_at = self._last_run_at + timedelta(seconds=settings.auto_upgrade_interval_seconds)
        self._last_error = None

        combined_results: list[FirmwareUpgradeItemResult] = []
        total_requested = 0
        total_succeeded = 0

        try:
            for controller in store.list_controllers():
                if not controller.enabled:
                    continue
                client: UniFiClientProtocol | None = None
                close_settings: Settings | None = None
                try:
                    client, close_settings = _client_for_controller(
                        controller.id, store, self._default_client
                    )
                    inventory = build_firmware_inventory(
                        controller.id,
                        client.get_access_points(),
                        settings,
                        client.source,
                    )
                    upgrade_macs = [item.mac for item in inventory.items if item.can_upgrade]
                    if not upgrade_macs:
                        continue
                    selected = [upgrade_macs[0]]
                    result = upgrade_access_points(
                        controller.id,
                        selected,
                        store,
                        settings,
                        action_store,
                        approved_by="auto-upgrade",
                        client=client,
                        close_settings=close_settings,
                    )
                    combined_results.extend(result.results)
                    total_requested += result.requested
                    total_succeeded += result.succeeded
                finally:
                    if close_settings is not None:
                        _close_client(client, close_settings)

            if total_requested == 0:
                self._last_result = None
                return None

            response = BulkFirmwareUpgradeResponse(
                controller_id="all",
                requested=total_requested,
                succeeded=total_succeeded,
                failed=total_requested - total_succeeded,
                results=combined_results,
            )
            self._last_result = response
            return response
        except Exception as exc:
            self._last_error = str(exc)
            logger.exception("Auto firmware upgrade cycle failed")
            raise

    async def _loop(self, settings: Settings) -> None:
        while True:
            try:
                from app.actions import action_store
                from app.controllers import ControllerStore

                store = ControllerStore(settings)
                await asyncio.to_thread(self._run_cycle, store, settings, action_store)
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
            await asyncio.sleep(settings.auto_upgrade_interval_seconds)


auto_upgrade_service = AutoUpgradeService()
