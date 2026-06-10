"""Background monitoring and metrics history for UniFi controllers."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.controllers import ControllerStore
from app.models import (
    ApMonitorMetrics,
    ControllerMonitorSnapshot,
    ControllerPublic,
    DeviceState,
    MonitoringStatus,
    RadioUtilization,
)
from app.unifi_client import UniFiClientProtocol, UniFiError, create_unifi_client

logger = logging.getLogger(__name__)


def build_snapshot(controller: ControllerPublic, aps: list) -> ControllerMonitorSnapshot:
    ap_metrics: list[ApMonitorMetrics] = []
    util_values: list[float] = []

    for ap in aps:
        radios: list[RadioUtilization] = []
        for radio in ap.radios:
            if radio.utilization_pct is not None:
                util_values.append(float(radio.utilization_pct))
            radios.append(
                RadioUtilization(
                    band=radio.band,
                    channel=radio.channel,
                    utilization_pct=radio.utilization_pct,
                )
            )
        ap_metrics.append(
            ApMonitorMetrics(
                mac=ap.mac,
                name=ap.name,
                state=ap.state,
                client_count=ap.client_count,
                radios=radios,
            )
        )

    connected_aps = sum(1 for ap in aps if ap.state == DeviceState.CONNECTED)
    offline_aps = len(aps) - connected_aps
    total_clients = sum(ap.client_count for ap in aps)
    avg_util = sum(util_values) / len(util_values) if util_values else None
    max_util = max(util_values) if util_values else None

    return ControllerMonitorSnapshot(
        controller_id=controller.id,
        controller_name=controller.name,
        collected_at=datetime.now(),
        total_clients=total_clients,
        connected_aps=connected_aps,
        offline_aps=offline_aps,
        total_aps=len(aps),
        avg_channel_util_pct=round(avg_util, 1) if avg_util is not None else None,
        max_channel_util_pct=round(max_util, 1) if max_util is not None else None,
        access_points=ap_metrics,
    )


def _client_for_controller(
    controller_id: str,
    store: ControllerStore,
    default_client: UniFiClientProtocol | None = None,
) -> tuple[UniFiClientProtocol, Settings | None]:
    from app.controllers import DEFAULT_CONTROLLER_ID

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


def collect_controller_snapshot(
    controller: ControllerPublic,
    store: ControllerStore,
    default_client: UniFiClientProtocol | None = None,
) -> ControllerMonitorSnapshot:
    client: UniFiClientProtocol | None = None
    close_settings: Settings | None = None
    error = ""
    try:
        client, close_settings = _client_for_controller(controller.id, store, default_client)
        aps = client.get_access_points()
        return build_snapshot(controller, aps)
    except UniFiError as exc:
        logger.warning(
            "Monitoring poll failed for controller %s: %s",
            controller.id,
            exc,
        )
        error = str(exc)
    except Exception as exc:
        logger.exception(
            "Monitoring poll failed unexpectedly for controller %s",
            controller.id,
        )
        error = str(exc)
    finally:
        if client is not None:
            _close_client(client, close_settings)

    return ControllerMonitorSnapshot(
        controller_id=controller.id,
        controller_name=controller.name,
        collected_at=datetime.now(),
        total_clients=0,
        connected_aps=0,
        offline_aps=0,
        total_aps=0,
        access_points=[],
        error=error or "Monitoring poll failed",
    )


class MonitoringStore:
    def __init__(self) -> None:
        self._path: Path | None = None
        self._max_samples = 120
        self._last_poll_at: datetime | None = None
        self._controllers: dict[str, list[ControllerMonitorSnapshot]] = {}

    def configure(self, settings: Settings) -> None:
        self._path = settings.monitoring_history_path
        self._max_samples = settings.monitoring_max_samples
        self._load()

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to load monitoring history: %s", exc)
            return

        last_poll = raw.get("last_poll_at")
        if isinstance(last_poll, str):
            self._last_poll_at = datetime.fromisoformat(last_poll)

        controllers = raw.get("controllers", {})
        if not isinstance(controllers, dict):
            return

        for controller_id, history in controllers.items():
            if not isinstance(history, list):
                continue
            snapshots: list[ControllerMonitorSnapshot] = []
            for item in history:
                if isinstance(item, dict):
                    snapshots.append(ControllerMonitorSnapshot.model_validate(item))
            self._controllers[controller_id] = snapshots[-self._max_samples :]

    def _save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_poll_at": self._last_poll_at.isoformat() if self._last_poll_at else None,
            "controllers": {
                controller_id: [snapshot.model_dump(mode="json") for snapshot in history]
                for controller_id, history in self._controllers.items()
            },
        }
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def record_snapshot(self, snapshot: ControllerMonitorSnapshot) -> None:
        history = self._controllers.setdefault(snapshot.controller_id, [])
        history.append(snapshot)
        if len(history) > self._max_samples:
            del history[: len(history) - self._max_samples]

    def finish_poll(self) -> None:
        self._last_poll_at = datetime.now()
        self._save()

    def latest(self, controller_id: str) -> ControllerMonitorSnapshot | None:
        history = self._controllers.get(controller_id, [])
        return history[-1] if history else None

    def history(self, controller_id: str, limit: int | None = None) -> list[ControllerMonitorSnapshot]:
        items = self._controllers.get(controller_id, [])
        if limit is None or limit >= len(items):
            return list(items)
        return items[-limit:]

    def latest_all(self) -> list[ControllerMonitorSnapshot]:
        return [
            history[-1]
            for history in self._controllers.values()
            if history
        ]

    def tracked_controller_count(self) -> int:
        return len(self._controllers)

    @property
    def last_poll_at(self) -> datetime | None:
        return self._last_poll_at


class MonitoringService:
    def __init__(self) -> None:
        self._store = MonitoringStore()
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._default_client: UniFiClientProtocol | None = None

    @property
    def store(self) -> MonitoringStore:
        return self._store

    def set_default_client(self, client: UniFiClientProtocol | None) -> None:
        self._default_client = client

    def status(self, settings: Settings) -> MonitoringStatus:
        interval = settings.monitoring_interval_seconds
        last_poll = self._store.last_poll_at
        next_poll = last_poll + timedelta(seconds=interval) if last_poll else None
        return MonitoringStatus(
            enabled=settings.monitoring_enabled,
            interval_seconds=interval,
            max_samples=settings.monitoring_max_samples,
            last_poll_at=last_poll,
            next_poll_at=next_poll,
            controllers_tracked=self._store.tracked_controller_count(),
        )

    def poll_all(
        self,
        controller_store: ControllerStore,
        settings: Settings | None = None,
    ) -> list[ControllerMonitorSnapshot]:
        active_settings = settings or get_settings()
        snapshots: list[ControllerMonitorSnapshot] = []
        for controller in controller_store.list_controllers():
            if not controller.enabled:
                continue
            default_client = self._default_client if controller.id == "default" else None
            snapshot = collect_controller_snapshot(controller, controller_store, default_client)
            self._store.record_snapshot(snapshot)
            snapshots.append(snapshot)
        self._store.finish_poll()
        logger.info(
            "Monitoring poll completed",
            extra={
                "extra_fields": {
                    "controllers": len(snapshots),
                    "interval_seconds": active_settings.monitoring_interval_seconds,
                }
            },
        )
        return snapshots

    async def start(self, default_client: UniFiClientProtocol | None = None) -> None:
        settings = get_settings()
        self._default_client = default_client
        self._store.configure(settings)
        if not settings.monitoring_enabled:
            logger.info("Monitoring disabled")
            return

        self._running = True
        self._task = asyncio.create_task(self._poll_loop())
        logger.info(
            "Monitoring started",
            extra={"extra_fields": {"interval_seconds": settings.monitoring_interval_seconds}},
        )

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _poll_loop(self) -> None:
        while self._running:
            settings = get_settings()
            controller_store = ControllerStore(settings)
            try:
                await asyncio.to_thread(self.poll_all, controller_store, settings)
            except Exception:
                logger.exception("Monitoring poll loop failed")
            await asyncio.sleep(settings.monitoring_interval_seconds)


monitoring_service = MonitoringService()
