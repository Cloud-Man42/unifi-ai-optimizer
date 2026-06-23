"""FastAPI application entry point."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.actions import action_store
from app.ai_client import AIClientProtocol, AIError, create_ai_client
from app.ai_watch import ai_watch_service, evaluate_controller
from app.config import Settings, get_settings
from app.controllers import ControllerStore, DEFAULT_CONTROLLER_ID
from app.logging_config import configure_logging
from app.models import (
    ActionExecuteResponse,
    ActionProposal,
    AIExplainRequest,
    AIExplainResponse,
    AIWatchLiveResponse,
    AIWatchStatus,
    AnalysisResult,
    ApFirmwareStatus,
    ApSshAccessStatus,
    ApSshInventoryResponse,
    AppStatus,
    ApproveActionRequest,
    ControllerCreateRequest,
    ControllerHealth,
    ControllerMonitoringResponse,
    ControllerPublic,
    ControllerAIWatchResponse,
    ControllerUpdateRequest,
    AutoUpgradeModeRequest,
    AutoUpgradeStatus,
    BulkFirmwareUpgradeRequest,
    BulkFirmwareUpgradeResponse,
    ExecuteActionRequest,
    FirmwareInventoryResponse,
    FirmwareRelease,
    HealthStatus,
    InventoryResponse,
    MonitoringLiveResponse,
    MultiControllerAnalysis,
    MonitoringStatus,
    OptimizerReport,
    ProposeActionRequest,
    RollbackActionRequest,
)
from app.monitoring import monitoring_service
from app.optimizer import OptimizerEngine
from app.firmware_catalog import FirmwareCatalogError, get_firmware_catalog, resolve_platform_code
from app.firmware_upgrade import auto_upgrade_service, build_firmware_inventory, upgrade_access_points
from app.firmware_utils import compare_firmware
from app.ap_ssh_access import fetch_ap_ssh_inventory, fetch_ap_ssh_status_from_mgmt
from app.unifi_client import UniFiClientProtocol, UniFiError, create_unifi_client

logger = logging.getLogger(__name__)


def get_unifi_client(settings: Settings = Depends(get_settings)) -> Iterator[UniFiClientProtocol]:
    """Return the lifespan-managed UniFi client, or create a short-lived fallback."""
    state_client = getattr(app.state, "unifi_client", None)
    if state_client is not None:
        yield state_client
        return

    client = create_unifi_client(settings)
    if not settings.unifi_mock_mode:
        client.login()
    try:
        yield client
    finally:
        if not settings.unifi_mock_mode:
            client.logout()


def get_optimizer(
    settings: Settings = Depends(get_settings),
    client=Depends(get_unifi_client),
) -> OptimizerEngine:
    return OptimizerEngine(client, settings)


def get_controller_store(settings: Settings = Depends(get_settings)) -> ControllerStore:
    return ControllerStore(settings)


def get_ai_client(settings: Settings = Depends(get_settings)) -> AIClientProtocol:
    return create_ai_client(settings)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    client = create_unifi_client(settings)
    app.state.unifi_client = client
    if not settings.unifi_mock_mode:
        try:
            client.login()
            app.state.unifi_connected = True
        except UniFiError as exc:
            logger.error("UniFi login failed at startup: %s", exc)
            app.state.unifi_connected = False
    else:
        app.state.unifi_connected = True
    logger.info(
        "UniFi AI Optimizer started",
        extra={
            "extra_fields": {
                "mock_mode": settings.unifi_mock_mode,
                "actions_enabled": settings.actions_enabled,
                "monitoring_enabled": settings.monitoring_enabled,
                "ai_watch_enabled": settings.ai_watch_enabled,
                "auto_upgrade_enabled": settings.auto_upgrade_enabled,
            }
        },
    )
    monitoring_service.set_default_client(client)
    ai_watch_service.set_default_client(client)
    auto_upgrade_service.set_default_client(client)
    await monitoring_service.start(default_client=client)
    await ai_watch_service.start(default_client=client)
    await auto_upgrade_service.start(settings)
    yield
    await auto_upgrade_service.stop()
    await ai_watch_service.stop()
    await monitoring_service.stop()
    if not settings.unifi_mock_mode:
        try:
            client.logout()
        except UniFiError:
            pass
    app.state.unifi_client = None


app = FastAPI(
    title="UniFi AI Optimizer",
    description=(
        "Read-only AI-native management and optimization tool for UniFi Network Controller. "
        "All write actions require explicit approval and are disabled by default."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

frontend_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/ui", StaticFiles(directory=frontend_dist, html=True), name="ui")


@app.get("/", response_model=AppStatus, tags=["system"])
def root(settings: Settings = Depends(get_settings)) -> AppStatus:
    connected = getattr(app.state, "unifi_connected", settings.unifi_mock_mode)
    return AppStatus(
        name=settings.app_name,
        version=settings.app_version,
        mode="mock" if settings.unifi_mock_mode else "live",
        unifi_connected=connected,
    )


@app.get("/health", response_model=HealthStatus, tags=["system"])
def health(
    settings: Settings = Depends(get_settings),
    client=Depends(get_unifi_client),
) -> HealthStatus:
    reachable = client.check_reachable() if settings.unifi_mock_mode else getattr(
        app.state, "unifi_connected", False
    )
    return HealthStatus(
        status="ok",
        mock_mode=settings.unifi_mock_mode,
        unifi_reachable=reachable,
    )


@app.get("/monitoring/status", response_model=MonitoringStatus, tags=["monitoring"])
def monitoring_status(settings: Settings = Depends(get_settings)) -> MonitoringStatus:
    return monitoring_service.status(settings)


def _ensure_monitoring_data(
    store: ControllerStore,
    settings: Settings,
    controller_id: str | None = None,
) -> None:
    if not settings.monitoring_enabled:
        return
    needs_poll = False
    if controller_id is None:
        needs_poll = not monitoring_service.store.latest_all()
    else:
        needs_poll = monitoring_service.store.latest(controller_id) is None
    if not needs_poll:
        return
    default_client = getattr(app.state, "unifi_client", None)
    monitoring_service.set_default_client(default_client)
    monitoring_service.poll_all(store, settings)


@app.get("/monitoring/live", response_model=MonitoringLiveResponse, tags=["monitoring"])
def monitoring_live(
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> MonitoringLiveResponse:
    _ensure_monitoring_data(store, settings)
    return MonitoringLiveResponse(
        status=monitoring_service.status(settings),
        snapshots=monitoring_service.store.latest_all(),
    )


@app.get(
    "/monitoring/controllers/{controller_id}",
    response_model=ControllerMonitoringResponse,
    tags=["monitoring"],
)
def monitoring_controller(
    controller_id: str,
    limit: int = 60,
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> ControllerMonitoringResponse:
    store.get_public(controller_id)
    _ensure_monitoring_data(store, settings, controller_id=controller_id)
    bounded_limit = max(1, min(limit, settings.monitoring_max_samples))
    return ControllerMonitoringResponse(
        status=monitoring_service.status(settings),
        latest=monitoring_service.store.latest(controller_id),
        history=monitoring_service.store.history(controller_id, bounded_limit),
    )


@app.post("/monitoring/poll", response_model=MonitoringLiveResponse, tags=["monitoring"])
def monitoring_poll(
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> MonitoringLiveResponse:
    if not settings.monitoring_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Monitoring is disabled. Set MONITORING_ENABLED=true.",
        )
    default_client = getattr(app.state, "unifi_client", None)
    monitoring_service.set_default_client(default_client)
    snapshots = monitoring_service.poll_all(store, settings)
    return MonitoringLiveResponse(
        status=monitoring_service.status(settings),
        snapshots=snapshots,
    )


@app.get("/controllers", response_model=list[ControllerPublic], tags=["controllers"])
def controllers_list(
    store: ControllerStore = Depends(get_controller_store),
) -> list[ControllerPublic]:
    return store.list_controllers()


@app.post(
    "/controllers",
    response_model=ControllerPublic,
    status_code=status.HTTP_201_CREATED,
    tags=["controllers"],
)
def controllers_add(
    body: ControllerCreateRequest,
    store: ControllerStore = Depends(get_controller_store),
) -> ControllerPublic:
    return store.add_controller(body)


@app.put("/controllers/{controller_id}", response_model=ControllerPublic, tags=["controllers"])
def controllers_update(
    controller_id: str,
    body: ControllerUpdateRequest,
    store: ControllerStore = Depends(get_controller_store),
) -> ControllerPublic:
    return store.update_controller(controller_id, body)


@app.delete(
    "/controllers/{controller_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["controllers"],
)
def controllers_delete(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
) -> Response:
    store.delete_controller(controller_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get(
    "/controllers/{controller_id}/health",
    response_model=ControllerHealth,
    tags=["controllers"],
)
def controller_health(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
) -> ControllerHealth:
    controller = store.get_public(controller_id)
    settings = store.settings_for(controller_id)
    client = create_unifi_client(settings)
    reachable = False
    try:
        if not settings.unifi_mock_mode:
            client.login()
        reachable = client.check_reachable()
    except UniFiError:
        reachable = False
    finally:
        if not settings.unifi_mock_mode:
            try:
                client.logout()
            except UniFiError:
                pass
    return ControllerHealth(
        controller=controller,
        health=HealthStatus(
            status="ok" if reachable else "degraded",
            mock_mode=settings.unifi_mock_mode,
            unifi_reachable=reachable,
        ),
    )


def _client_for_controller(controller_id: str, store: ControllerStore):
    if controller_id == DEFAULT_CONTROLLER_ID:
        state_client = getattr(app.state, "unifi_client", None)
        if state_client is not None:
            return state_client, None

    settings = store.settings_for(controller_id)
    client = create_unifi_client(settings)
    if not settings.unifi_mock_mode:
        client.login()
    return client, settings


def _close_controller_client(client, settings: Settings | None) -> None:
    if settings is not None and not settings.unifi_mock_mode:
        try:
            client.logout()
        except UniFiError:
            pass


@app.get(
    "/controllers/{controller_id}/inventory/aps",
    response_model=InventoryResponse,
    tags=["controllers"],
)
def controller_inventory_aps(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
) -> InventoryResponse:
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(controller_id, store)
        aps = client.get_access_points()
        return InventoryResponse(source=client.source, count=len(aps), items=aps)
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.get(
    "/controllers/{controller_id}/inventory/clients",
    response_model=InventoryResponse,
    tags=["controllers"],
)
def controller_inventory_clients(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
) -> InventoryResponse:
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(controller_id, store)
        clients = client.get_clients()
        return InventoryResponse(source=client.source, count=len(clients), items=clients)
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.get(
    "/controllers/{controller_id}/optimizer/analyze",
    response_model=AnalysisResult,
    tags=["controllers"],
)
def controller_optimizer_analyze(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
) -> AnalysisResult:
    settings = store.settings_for(controller_id)
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(controller_id, store)
        result = OptimizerEngine(client, settings).analyze()
        action_store.cache_recommendations(result.recommendations)
        return result
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.get(
    "/optimizer/analyze-all",
    response_model=MultiControllerAnalysis,
    tags=["optimizer"],
)
def optimizer_analyze_all(
    store: ControllerStore = Depends(get_controller_store),
) -> MultiControllerAnalysis:
    results: dict[str, AnalysisResult] = {}
    errors: dict[str, str] = {}
    for controller in store.list_controllers():
        if not controller.enabled:
            continue
        try:
            results[controller.id] = controller_optimizer_analyze(controller.id, store)
        except HTTPException as exc:
            errors[controller.id] = str(exc.detail)
    return MultiControllerAnalysis(analyzed_at=datetime.now(), controllers=results, errors=errors)


@app.get("/inventory/aps", response_model=InventoryResponse, tags=["inventory"])
def inventory_aps(client=Depends(get_unifi_client)) -> InventoryResponse:
    try:
        aps = client.get_access_points()
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return InventoryResponse(source=client.source, count=len(aps), items=aps)


@app.get("/firmware/catalog", response_model=FirmwareRelease, tags=["firmware"])
def firmware_catalog_lookup(
    model: str,
    board_rev: str | None = None,
    settings: Settings = Depends(get_settings),
) -> FirmwareRelease:
    platform_code = resolve_platform_code(model, board_rev)
    if platform_code is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No platform mapping found for model '{model}'",
        )
    try:
        return get_firmware_catalog(settings).get_latest(platform_code)
    except FirmwareCatalogError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/controllers/{controller_id}/inventory/aps/{mac}/firmware",
    response_model=ApFirmwareStatus,
    tags=["firmware"],
)
def controller_ap_firmware_status(
    controller_id: str,
    mac: str,
    store: ControllerStore = Depends(get_controller_store),
    settings: Settings = Depends(get_settings),
) -> ApFirmwareStatus:
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(controller_id, store)
        snapshot = client.get_device_config_by_mac(mac)
        model = str(snapshot.get("model") or "Unknown")
        board_rev = snapshot.get("board_rev")
        platform_code = resolve_platform_code(model, str(board_rev) if board_rev else None)
        installed = str(snapshot.get("version") or snapshot.get("fw_version") or "unknown")
        status_payload = ApFirmwareStatus(
            mac=mac,
            name=str(snapshot.get("name") or snapshot.get("hostname") or mac),
            model=model,
            platform_code=platform_code,
            installed_firmware=installed,
        )
        if platform_code is None:
            status_payload.lookup_error = f"No platform mapping for model '{model}'"
            return status_payload
        catalog = get_firmware_catalog(settings)
        try:
            release = catalog.get_latest(platform_code)
            status_payload.latest_firmware = release.version
            status_payload.download_url = release.download_url
            status_payload.is_stale = compare_firmware(installed, release.version) < 0
        except FirmwareCatalogError as exc:
            status_payload.lookup_error = str(exc)
            is_stale, target = catalog.is_stale(installed, platform_code)
            status_payload.latest_firmware = target
            status_payload.is_stale = is_stale
        return status_payload
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.get(
    "/controllers/{controller_id}/firmware/inventory",
    response_model=FirmwareInventoryResponse,
    tags=["firmware"],
)
def controller_firmware_inventory(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
    settings: Settings = Depends(get_settings),
) -> FirmwareInventoryResponse:
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(controller_id, store)
        return build_firmware_inventory(
            controller_id,
            client.get_access_points(),
            settings,
            client.source,
        )
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.get(
    "/controllers/{controller_id}/inventory/aps/ssh-access",
    response_model=ApSshInventoryResponse,
    tags=["inventory"],
)
def controller_ap_ssh_access(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
    settings: Settings = Depends(get_settings),
) -> ApSshInventoryResponse:
    controller_settings = store.settings_for(controller_id)
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(controller_id, store)
        mgmt_raw = client.get_site_mgmt_settings()
        return fetch_ap_ssh_inventory(
            controller_id,
            controller_settings.unifi_site,
            client.source,
            client.get_access_points(),
            mgmt_raw,
            settings,
        )
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.get(
    "/controllers/{controller_id}/inventory/aps/ssh-access/status",
    response_model=ApSshAccessStatus,
    tags=["inventory"],
)
def controller_ap_ssh_access_status(
    controller_id: str,
    store: ControllerStore = Depends(get_controller_store),
    settings: Settings = Depends(get_settings),
) -> ApSshAccessStatus:
    controller_settings = store.settings_for(controller_id)
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(controller_id, store)
        mgmt_raw = client.get_site_mgmt_settings()
        return fetch_ap_ssh_status_from_mgmt(
            controller_id,
            controller_settings.unifi_site,
            mgmt_raw,
            settings,
        )
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.post(
    "/firmware/upgrade-selected",
    response_model=BulkFirmwareUpgradeResponse,
    tags=["firmware"],
)
def firmware_upgrade_selected(
    body: BulkFirmwareUpgradeRequest,
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> BulkFirmwareUpgradeResponse:
    default_client = getattr(app.state, "unifi_client", None)
    return upgrade_access_points(
        body.controller_id,
        body.macs,
        store,
        settings,
        action_store,
        body.approved_by,
        default_client=default_client,
    )


@app.get("/firmware/auto-upgrade/status", response_model=AutoUpgradeStatus, tags=["firmware"])
def firmware_auto_upgrade_status(settings: Settings = Depends(get_settings)) -> AutoUpgradeStatus:
    return auto_upgrade_service.status(settings)


@app.post("/firmware/auto-upgrade/mode", response_model=AutoUpgradeStatus, tags=["firmware"])
async def firmware_auto_upgrade_mode(
    body: AutoUpgradeModeRequest,
    settings: Settings = Depends(get_settings),
) -> AutoUpgradeStatus:
    status_payload = auto_upgrade_service.set_enabled(settings, body.enabled)
    if body.enabled:
        await auto_upgrade_service.start(settings)
    else:
        await auto_upgrade_service.stop()
    return status_payload


@app.post("/firmware/auto-upgrade/run", response_model=BulkFirmwareUpgradeResponse, tags=["firmware"])
def firmware_auto_upgrade_run(
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> BulkFirmwareUpgradeResponse:
    result = auto_upgrade_service.run_once(store, settings, action_store)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No access points with available firmware upgrades were found",
        )
    return result


@app.get("/inventory/clients", response_model=InventoryResponse, tags=["inventory"])
def inventory_clients(client=Depends(get_unifi_client)) -> InventoryResponse:
    try:
        clients = client.get_clients()
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return InventoryResponse(source=client.source, count=len(clients), items=clients)


@app.get("/optimizer/analyze", response_model=AnalysisResult, tags=["optimizer"])
def optimizer_analyze(optimizer: OptimizerEngine = Depends(get_optimizer)) -> AnalysisResult:
    try:
        result = optimizer.analyze()
        action_store.cache_recommendations(result.recommendations)
        return result
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get("/optimizer/report", response_model=OptimizerReport, tags=["optimizer"])
def optimizer_report(optimizer: OptimizerEngine = Depends(get_optimizer)) -> OptimizerReport:
    try:
        report = optimizer.build_report()
        action_store.cache_recommendations(report.recommendations)
        return report
    except UniFiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.post("/ai/explain", response_model=AIExplainResponse, tags=["ai"])
def ai_explain_recommendation(
    body: AIExplainRequest,
    settings: Settings = Depends(get_settings),
    ai_client: AIClientProtocol = Depends(get_ai_client),
) -> AIExplainResponse:
    if not settings.ai_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI explanations are disabled. Set AI_ENABLED=true after configuring a local provider.",
        )

    recommendation = action_store.get_recommendation(body.recommendation_id)
    if recommendation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Recommendation '{body.recommendation_id}' not found. "
                "Run GET /optimizer/analyze first."
            ),
        )

    try:
        explanation = ai_client.explain_recommendation(recommendation)
    except AIError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return AIExplainResponse(
        recommendation_id=recommendation.id,
        provider=settings.ai_provider,
        model=settings.ai_model,
        explanation=explanation,
    )


def _ai_watch_unavailable_detail(settings: Settings) -> str:
    if not settings.ai_enabled:
        return "AI is disabled. Set AI_ENABLED=true and configure a local provider."
    if not settings.ai_watch_enabled:
        return "Continuous AI quality watch is disabled. Set AI_WATCH_ENABLED=true."
    return "AI quality watch is unavailable."


@app.get("/ai/watch/status", response_model=AIWatchStatus, tags=["ai"])
def ai_watch_status(settings: Settings = Depends(get_settings)) -> AIWatchStatus:
    return ai_watch_service.status(settings)


@app.get("/ai/watch/live", response_model=AIWatchLiveResponse, tags=["ai"])
def ai_watch_live(settings: Settings = Depends(get_settings)) -> AIWatchLiveResponse:
    return AIWatchLiveResponse(
        status=ai_watch_service.status(settings),
        assessments=ai_watch_service.store.latest_all(),
    )


@app.get(
    "/ai/watch/controllers/{controller_id}",
    response_model=ControllerAIWatchResponse,
    tags=["ai"],
)
def ai_watch_controller(
    controller_id: str,
    limit: int = 12,
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> ControllerAIWatchResponse:
    store.get_public(controller_id)
    bounded_limit = max(1, min(limit, settings.ai_watch_max_samples))
    return ControllerAIWatchResponse(
        status=ai_watch_service.status(settings),
        latest=ai_watch_service.store.latest(controller_id),
        history=ai_watch_service.store.history(controller_id, bounded_limit),
    )


@app.post("/ai/watch/evaluate", response_model=AIWatchLiveResponse, tags=["ai"])
def ai_watch_evaluate(
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
    ai_client: AIClientProtocol = Depends(get_ai_client),
) -> AIWatchLiveResponse:
    if not ai_watch_service.is_active(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_ai_watch_unavailable_detail(settings),
        )
    default_client = getattr(app.state, "unifi_client", None)
    ai_watch_service.set_default_client(default_client)
    assessments = ai_watch_service.evaluate_all(store, settings, ai_client)
    return AIWatchLiveResponse(
        status=ai_watch_service.status(settings),
        assessments=assessments,
    )


@app.post(
    "/ai/watch/controllers/{controller_id}/evaluate",
    response_model=ControllerAIWatchResponse,
    tags=["ai"],
)
def ai_watch_evaluate_controller(
    controller_id: str,
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
    ai_client: AIClientProtocol = Depends(get_ai_client),
) -> ControllerAIWatchResponse:
    if not ai_watch_service.is_active(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_ai_watch_unavailable_detail(settings),
        )
    controller = store.get_public(controller_id)
    default_client = getattr(app.state, "unifi_client", None)
    assessment = evaluate_controller(
        controller,
        store,
        settings,
        ai_client,
        ai_watch_service.store,
        default_client,
    )
    ai_watch_service.store.record_assessment(assessment)
    ai_watch_service.store.finish_eval()
    return ControllerAIWatchResponse(
        status=ai_watch_service.status(settings),
        latest=assessment,
        history=ai_watch_service.store.history(controller_id, settings.ai_watch_max_samples),
    )


@app.post("/actions/propose", response_model=ActionProposal, tags=["actions"])
def actions_propose(
    body: ProposeActionRequest,
    settings: Settings = Depends(get_settings),
) -> ActionProposal:
    recommendation = action_store.get_recommendation(body.recommendation_id)
    if recommendation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Recommendation '{body.recommendation_id}' not found. "
                "Run GET /optimizer/analyze first."
            ),
        )
    return action_store.propose(
        recommendation,
        body.params,
        settings,
        controller_id=body.controller_id,
        action_type=body.action_type,
    )


@app.post("/actions/approve", response_model=ActionProposal, tags=["actions"])
def actions_approve(body: ApproveActionRequest) -> ActionProposal:
    return action_store.approve(body.proposal_id, body.approved_by)


@app.post(
    "/actions/execute",
    response_model=ActionExecuteResponse,
    responses={403: {"description": "Write actions disabled"}},
    tags=["actions"],
)
def actions_execute(
    body: ExecuteActionRequest,
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> ActionExecuteResponse:
    proposal = action_store.get_proposal(body.proposal_id)
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Proposal '{body.proposal_id}' not found",
        )
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(proposal.controller_id, store)
        return action_store.execute(body.proposal_id, settings, client, body.approved_by)
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)


@app.post(
    "/actions/rollback",
    response_model=ActionExecuteResponse,
    responses={403: {"description": "Write actions disabled"}},
    tags=["actions"],
)
def actions_rollback(
    body: RollbackActionRequest,
    settings: Settings = Depends(get_settings),
    store: ControllerStore = Depends(get_controller_store),
) -> ActionExecuteResponse:
    proposal = action_store.get_proposal(body.proposal_id)
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Proposal '{body.proposal_id}' not found",
        )
    client = None
    close_settings = None
    try:
        client, close_settings = _client_for_controller(proposal.controller_id, store)
        return action_store.rollback(body.proposal_id, settings, client, body.approved_by)
    finally:
        if client is not None:
            _close_controller_client(client, close_settings)
