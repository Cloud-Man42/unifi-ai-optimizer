"""Continuous AI evaluation of WiFi quality from monitoring and optimizer data."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.ai_client import AIClientProtocol, AIError, create_ai_client
from app.config import Settings, get_settings
from app.controllers import ControllerStore
from app.models import (
    AIWatchAssessment,
    AIWatchConcern,
    AIWatchOverallStatus,
    AIWatchStatus,
    AnalysisResult,
    ControllerMonitorSnapshot,
    ControllerPublic,
    Severity,
)
from app.monitoring import monitoring_service
from app.optimizer import OptimizerEngine
from app.unifi_client import UniFiClientProtocol, UniFiError, create_unifi_client

logger = logging.getLogger(__name__)


def _metrics_fingerprint(snapshot: ControllerMonitorSnapshot | None) -> str:
    if snapshot is None:
        return "none"
    payload = {
        "total_clients": snapshot.total_clients,
        "connected_aps": snapshot.connected_aps,
        "offline_aps": snapshot.offline_aps,
        "avg_channel_util_pct": snapshot.avg_channel_util_pct,
        "max_channel_util_pct": snapshot.max_channel_util_pct,
        "access_points": [
            {
                "mac": ap.mac,
                "state": ap.state.value,
                "client_count": ap.client_count,
                "radios": [
                    {
                        "band": radio.band,
                        "channel": radio.channel,
                        "utilization_pct": radio.utilization_pct,
                    }
                    for radio in ap.radios
                ],
            }
            for ap in snapshot.access_points
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _should_evaluate(
    settings: Settings,
    snapshot: ControllerMonitorSnapshot | None,
    last_fingerprint: str | None,
) -> tuple[bool, str | None]:
    if snapshot is None:
        return True, None
    if snapshot.error:
        return True, None

    if settings.ai_watch_skip_if_unchanged and last_fingerprint:
        current = _metrics_fingerprint(snapshot)
        if current == last_fingerprint:
            return False, "Metrics unchanged since last evaluation"

    max_util = snapshot.max_channel_util_pct or 0.0
    offline_aps = snapshot.offline_aps
    min_util = settings.ai_watch_min_util_trigger

    if min_util > 0 and max_util < min_util:
        if settings.ai_watch_offline_trigger and offline_aps > 0:
            return True, None
        return False, f"Peak channel util {max_util}% below trigger {min_util}%"

    return True, None


def build_eval_context(
    controller: ControllerPublic,
    settings: Settings,
    monitoring_history: list[ControllerMonitorSnapshot],
    analysis: AnalysisResult | None,
) -> dict[str, Any]:
    latest = monitoring_history[-1] if monitoring_history else None
    trend: list[dict[str, Any]] = []
    if settings.ai_watch_include_monitoring_trend:
        samples = monitoring_history[-settings.ai_watch_trend_samples :]
        trend = [
            {
                "collected_at": item.collected_at.isoformat(),
                "total_clients": item.total_clients,
                "connected_aps": item.connected_aps,
                "offline_aps": item.offline_aps,
                "avg_channel_util_pct": item.avg_channel_util_pct,
                "max_channel_util_pct": item.max_channel_util_pct,
            }
            for item in samples
        ]

    context: dict[str, Any] = {
        "controller": {
            "id": controller.id,
            "name": controller.name,
            "site": controller.site,
        },
        "latest_monitoring": latest.model_dump(mode="json") if latest else None,
        "monitoring_trend": trend,
    }

    if settings.ai_watch_include_rule_findings and analysis is not None:
        context["optimizer_findings"] = {
            "analyzed_at": analysis.analyzed_at.isoformat(),
            "rules_evaluated": analysis.rules_evaluated,
            "recommendations": [
                {
                    "rule_id": rec.rule_id,
                    "severity": rec.severity.value,
                    "affected_device": rec.affected_device,
                    "finding": rec.finding,
                    "recommended_action": rec.recommended_action,
                    "confidence_score": rec.confidence_score,
                }
                for rec in analysis.recommendations
            ],
        }

    return context


def _parse_ai_watch_response(raw: str) -> dict[str, Any]:
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIError("AI watch response was not valid JSON") from exc

    if not isinstance(data, dict):
        raise AIError("AI watch response must be a JSON object")
    return data


def _coerce_overall_status(value: Any) -> AIWatchOverallStatus:
    if isinstance(value, str):
        normalized = value.strip().lower()
        for status in AIWatchOverallStatus:
            if status.value == normalized:
                return status
    return AIWatchOverallStatus.UNKNOWN


def _coerce_severity(value: Any) -> Severity:
    if isinstance(value, str):
        normalized = value.strip().lower()
        for severity in Severity:
            if severity.value == normalized:
                return severity
    return Severity.MEDIUM


def parse_ai_watch_assessment(
    controller: ControllerPublic,
    settings: Settings,
    context: dict[str, Any],
    raw_response: str,
) -> AIWatchAssessment:
    data = _parse_ai_watch_response(raw_response)
    quality_score = data.get("quality_score")
    if isinstance(quality_score, float):
        quality_score = int(round(quality_score))
    if not isinstance(quality_score, int):
        quality_score = None

    concerns: list[AIWatchConcern] = []
    for item in data.get("concerns") or []:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        detail = item.get("detail")
        if not isinstance(title, str) or not isinstance(detail, str):
            continue
        concerns.append(
            AIWatchConcern(
                severity=_coerce_severity(item.get("severity")),
                title=title.strip(),
                detail=detail.strip(),
            )
        )

    suggestions: list[str] = []
    for item in data.get("suggestions") or []:
        if isinstance(item, str) and item.strip():
            suggestions.append(item.strip())

    summary = data.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        summary = "AI quality assessment completed."

    latest = context.get("latest_monitoring") or {}
    metrics_snapshot = {
        "total_clients": latest.get("total_clients"),
        "connected_aps": latest.get("connected_aps"),
        "offline_aps": latest.get("offline_aps"),
        "avg_channel_util_pct": latest.get("avg_channel_util_pct"),
        "max_channel_util_pct": latest.get("max_channel_util_pct"),
    }

    return AIWatchAssessment(
        controller_id=controller.id,
        controller_name=controller.name,
        quality_score=quality_score,
        overall_status=_coerce_overall_status(data.get("overall_status")),
        summary=summary.strip(),
        concerns=concerns,
        suggestions=suggestions,
        provider=settings.ai_provider,
        model=settings.ai_model,
        metrics_snapshot=metrics_snapshot,
    )


def evaluate_controller(
    controller: ControllerPublic,
    store: ControllerStore,
    settings: Settings,
    ai_client: AIClientProtocol,
    watch_store: AIWatchStore,
    default_client: UniFiClientProtocol | None = None,
) -> AIWatchAssessment:
    monitoring_history = monitoring_service.store.history(
        controller.id,
        settings.ai_watch_trend_samples if settings.ai_watch_include_monitoring_trend else 1,
    )
    latest_snapshot = monitoring_history[-1] if monitoring_history else None
    last_assessment = watch_store.latest(controller.id)
    last_fingerprint = watch_store.last_fingerprint(controller.id)
    if last_fingerprint is None and last_assessment is not None:
        last_fingerprint = _metrics_fingerprint_from_assessment(last_assessment)

    should_run, skip_reason = _should_evaluate(settings, latest_snapshot, last_fingerprint)
    if not should_run and skip_reason:
        return AIWatchAssessment(
            controller_id=controller.id,
            controller_name=controller.name,
            summary=skip_reason,
            provider=settings.ai_provider,
            model=settings.ai_model,
            skipped=True,
            skip_reason=skip_reason,
            metrics_snapshot=_metrics_snapshot_from_monitoring(latest_snapshot),
        )

    analysis: AnalysisResult | None = None
    if settings.ai_watch_include_rule_findings:
        client: UniFiClientProtocol | None = None
        close_settings: Settings | None = None
        try:
            from app.controllers import DEFAULT_CONTROLLER_ID

            if controller.id == DEFAULT_CONTROLLER_ID and default_client is not None:
                client = default_client
            else:
                controller_settings = store.settings_for(controller.id)
                client = create_unifi_client(controller_settings)
                close_settings = controller_settings
                if not controller_settings.unifi_mock_mode:
                    client.login()
            analysis = OptimizerEngine(client, store.settings_for(controller.id)).analyze()
        except (UniFiError, Exception) as exc:
            logger.warning("AI watch optimizer pass failed for %s: %s", controller.id, exc)
        finally:
            if close_settings is not None and client is not None and not close_settings.unifi_mock_mode:
                try:
                    client.logout()
                except UniFiError:
                    pass

    context = build_eval_context(controller, settings, monitoring_history, analysis)
    try:
        raw_response = ai_client.evaluate_wifi_quality(context, settings)
        assessment = parse_ai_watch_assessment(controller, settings, context, raw_response)
    except AIError as exc:
        return AIWatchAssessment(
            controller_id=controller.id,
            controller_name=controller.name,
            summary="AI quality evaluation failed.",
            provider=settings.ai_provider,
            model=settings.ai_model,
            error=str(exc),
            metrics_snapshot=_metrics_snapshot_from_monitoring(latest_snapshot),
        )

    return assessment


def _metrics_snapshot_from_monitoring(snapshot: ControllerMonitorSnapshot | None) -> dict[str, Any]:
    if snapshot is None:
        return {}
    return {
        "total_clients": snapshot.total_clients,
        "connected_aps": snapshot.connected_aps,
        "offline_aps": snapshot.offline_aps,
        "avg_channel_util_pct": snapshot.avg_channel_util_pct,
        "max_channel_util_pct": snapshot.max_channel_util_pct,
    }


def _metrics_fingerprint_from_assessment(assessment: AIWatchAssessment) -> str | None:
    metrics = assessment.metrics_snapshot
    if not metrics:
        return None
    encoded = json.dumps(metrics, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class AIWatchStore:
    def __init__(self) -> None:
        self._path: Path | None = None
        self._max_samples = 48
        self._last_eval_at: datetime | None = None
        self._controllers: dict[str, list[AIWatchAssessment]] = {}
        self._fingerprints: dict[str, str] = {}

    def configure(self, settings: Settings) -> None:
        self._path = settings.ai_watch_history_path
        self._max_samples = settings.ai_watch_max_samples
        self._load()

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to load AI watch history: %s", exc)
            return

        last_eval = raw.get("last_eval_at")
        if isinstance(last_eval, str):
            self._last_eval_at = datetime.fromisoformat(last_eval)

        controllers = raw.get("controllers", {})
        if not isinstance(controllers, dict):
            return

        for controller_id, history in controllers.items():
            if not isinstance(history, list):
                continue
            assessments: list[AIWatchAssessment] = []
            for item in history:
                if isinstance(item, dict):
                    assessments.append(AIWatchAssessment.model_validate(item))
            self._controllers[controller_id] = assessments[-self._max_samples :]
            if assessments:
                self._fingerprints[controller_id] = _metrics_fingerprint_from_assessment(
                    assessments[-1]
                ) or ""

    def _save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_eval_at": self._last_eval_at.isoformat() if self._last_eval_at else None,
            "controllers": {
                controller_id: [item.model_dump(mode="json") for item in history]
                for controller_id, history in self._controllers.items()
            },
        }
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def record_assessment(self, assessment: AIWatchAssessment) -> None:
        history = self._controllers.setdefault(assessment.controller_id, [])
        history.append(assessment)
        if len(history) > self._max_samples:
            del history[: len(history) - self._max_samples]
        if not assessment.skipped and assessment.error is None:
            self._fingerprints[assessment.controller_id] = _metrics_fingerprint_from_assessment(
                assessment
            ) or _metrics_fingerprint_from_assessment(
                AIWatchAssessment(
                    controller_id=assessment.controller_id,
                    controller_name=assessment.controller_name,
                    summary=assessment.summary,
                    provider=assessment.provider,
                    model=assessment.model,
                    metrics_snapshot=assessment.metrics_snapshot,
                )
            ) or ""

    def finish_eval(self) -> None:
        self._last_eval_at = datetime.now()
        self._save()

    def latest(self, controller_id: str) -> AIWatchAssessment | None:
        history = self._controllers.get(controller_id, [])
        return history[-1] if history else None

    def last_fingerprint(self, controller_id: str) -> str | None:
        value = self._fingerprints.get(controller_id)
        return value or None

    def history(self, controller_id: str, limit: int | None = None) -> list[AIWatchAssessment]:
        items = self._controllers.get(controller_id, [])
        if limit is None or limit >= len(items):
            return list(items)
        return items[-limit:]

    def latest_all(self) -> list[AIWatchAssessment]:
        return [history[-1] for history in self._controllers.values() if history]

    def tracked_controller_count(self) -> int:
        return len(self._controllers)

    @property
    def last_eval_at(self) -> datetime | None:
        return self._last_eval_at


class AIWatchService:
    def __init__(self) -> None:
        self._store = AIWatchStore()
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._default_client: UniFiClientProtocol | None = None

    @property
    def store(self) -> AIWatchStore:
        return self._store

    def set_default_client(self, client: UniFiClientProtocol | None) -> None:
        self._default_client = client

    def is_active(self, settings: Settings) -> bool:
        return settings.ai_enabled and settings.ai_watch_enabled

    def status(self, settings: Settings) -> AIWatchStatus:
        interval = settings.ai_watch_interval_seconds
        last_eval = self._store.last_eval_at
        next_eval = last_eval + timedelta(seconds=interval) if last_eval else None
        return AIWatchStatus(
            enabled=settings.ai_watch_enabled,
            ai_enabled=settings.ai_enabled,
            active=self.is_active(settings),
            interval_seconds=interval,
            max_samples=settings.ai_watch_max_samples,
            include_monitoring_trend=settings.ai_watch_include_monitoring_trend,
            trend_samples=settings.ai_watch_trend_samples,
            include_rule_findings=settings.ai_watch_include_rule_findings,
            min_util_trigger=settings.ai_watch_min_util_trigger,
            offline_trigger=settings.ai_watch_offline_trigger,
            skip_if_unchanged=settings.ai_watch_skip_if_unchanged,
            temperature=settings.ai_watch_temperature,
            max_tokens=settings.ai_watch_max_tokens,
            last_eval_at=last_eval,
            next_eval_at=next_eval,
            controllers_tracked=self._store.tracked_controller_count(),
        )

    def evaluate_all(
        self,
        controller_store: ControllerStore,
        settings: Settings | None = None,
        ai_client: AIClientProtocol | None = None,
    ) -> list[AIWatchAssessment]:
        active_settings = settings or get_settings()
        if not self.is_active(active_settings):
            return []

        active_ai_client = ai_client or create_ai_client(active_settings)
        assessments: list[AIWatchAssessment] = []
        for controller in controller_store.list_controllers():
            if not controller.enabled:
                continue
            assessment = evaluate_controller(
                controller,
                controller_store,
                active_settings,
                active_ai_client,
                self._store,
                self._default_client,
            )
            self._store.record_assessment(assessment)
            assessments.append(assessment)
        self._store.finish_eval()
        logger.info(
            "AI watch evaluation completed",
            extra={
                "extra_fields": {
                    "controllers": len(assessments),
                    "interval_seconds": active_settings.ai_watch_interval_seconds,
                }
            },
        )
        return assessments

    async def start(self, default_client: UniFiClientProtocol | None = None) -> None:
        settings = get_settings()
        self._default_client = default_client
        self._store.configure(settings)
        if not settings.ai_watch_enabled:
            logger.info("AI watch disabled")
            return
        if not settings.ai_enabled:
            logger.warning("AI watch enabled but AI_ENABLED=false; background loop will not run")
            return

        self._running = True
        self._task = asyncio.create_task(self._eval_loop())
        logger.info(
            "AI watch started",
            extra={"extra_fields": {"interval_seconds": settings.ai_watch_interval_seconds}},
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

    async def _eval_loop(self) -> None:
        while self._running:
            settings = get_settings()
            if not self.is_active(settings):
                await asyncio.sleep(settings.ai_watch_interval_seconds)
                continue
            controller_store = ControllerStore(settings)
            try:
                await asyncio.to_thread(self.evaluate_all, controller_store, settings)
            except Exception:
                logger.exception("AI watch evaluation loop failed")
            await asyncio.sleep(settings.ai_watch_interval_seconds)


ai_watch_service = AIWatchService()
