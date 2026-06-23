"""Rule-based optimizer engine for UniFi wireless networks."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime
from typing import Callable

from app.config import Settings
from app.models import (
    AccessPoint,
    AnalysisResult,
    Client,
    DeviceState,
    NetworkEvent,
    OptimizerReport,
    Recommendation,
    ReportSummary,
    RiskLevel,
    Severity,
)
from app.firmware_catalog import FirmwareCatalogError, get_firmware_catalog
from app.firmware_utils import compare_firmware

logger = logging.getLogger(__name__)

RuleFn = Callable[
    [list[AccessPoint], list[Client], list[NetworkEvent], Settings],
    list[Recommendation],
]

STANDARD_2G_CHANNELS = {1, 6, 11}


def _make_recommendation(
    rule_id: str,
    severity: Severity,
    affected_device: str,
    finding: str,
    reasoning: str,
    recommended_action: str,
    risk_level: RiskLevel,
    confidence_score: float,
    rollback_hint: str,
    evidence: dict,
) -> Recommendation:
    return Recommendation(
        rule_id=rule_id,
        severity=severity,
        affected_device=affected_device,
        finding=finding,
        reasoning=reasoning,
        recommended_action=recommended_action,
        risk_level=risk_level,
        confidence_score=round(min(max(confidence_score, 0.0), 1.0), 2),
        approval_required=True,
        rollback_hint=rollback_hint,
        evidence=evidence,
    )


def rule_ap_offline(
    aps: list[AccessPoint],
    _clients: list[Client],
    _events: list[NetworkEvent],
    _settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    for ap in aps:
        if ap.state in {DeviceState.OFFLINE, DeviceState.DISCONNECTED}:
            results.append(
                _make_recommendation(
                    rule_id="ap_offline",
                    severity=Severity.CRITICAL,
                    affected_device=ap.name,
                    finding=f"Access point {ap.name} is offline",
                    reasoning=(
                        f"AP {ap.name} ({ap.mac}) reports state '{ap.state.value}'. "
                        "Offline APs cause coverage gaps and client disconnections."
                    ),
                    recommended_action=(
                        "Verify power and network connectivity. Check PoE switch port, "
                        "cable, and controller adoption status. Restart AP if reachable."
                    ),
                    risk_level=RiskLevel.LOW,
                    confidence_score=0.98,
                    rollback_hint="No configuration change needed; restore connectivity only.",
                    evidence={"mac": ap.mac, "state": ap.state.value, "model": ap.model},
                )
            )
    return results


def rule_high_channel_util(
    aps: list[AccessPoint],
    _clients: list[Client],
    _events: list[NetworkEvent],
    settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    threshold = settings.optimizer_channel_util_threshold
    for ap in aps:
        for radio in ap.radios:
            if radio.utilization_pct is not None and radio.utilization_pct > threshold:
                confidence = min(0.95, 0.7 + (radio.utilization_pct - threshold) / 100)
                results.append(
                    _make_recommendation(
                        rule_id="high_channel_util",
                        severity=Severity.HIGH,
                        affected_device=ap.name,
                        finding=(
                            f"High channel utilization ({radio.utilization_pct:.0f}%) "
                            f"on {radio.band}"
                        ),
                        reasoning=(
                            f"Airtime utilization on {ap.name} {radio.band} radio exceeds "
                            f"{threshold}%. This indicates congestion and may cause latency "
                            "and retries."
                        ),
                        recommended_action=(
                            "Review channel assignment and TX power. Consider load balancing, "
                            "band steering, or adding capacity on this floor."
                        ),
                        risk_level=RiskLevel.MEDIUM,
                        confidence_score=confidence,
                        rollback_hint="Revert channel/power changes to previous values.",
                        evidence={
                            "mac": ap.mac,
                            "band": radio.band,
                            "channel": radio.channel,
                            "utilization_pct": radio.utilization_pct,
                        },
                    )
                )
    return results


def rule_client_overload(
    aps: list[AccessPoint],
    _clients: list[Client],
    _events: list[NetworkEvent],
    settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    threshold = settings.optimizer_client_overload_threshold
    for ap in aps:
        if ap.state != DeviceState.CONNECTED:
            continue
        if ap.client_count > threshold:
            confidence = min(0.95, 0.75 + (ap.client_count - threshold) / 50)
            results.append(
                _make_recommendation(
                    rule_id="client_overload",
                    severity=Severity.HIGH,
                    affected_device=ap.name,
                    finding=f"Too many clients ({ap.client_count}) on single AP",
                    reasoning=(
                        f"AP {ap.name} serves {ap.client_count} clients, exceeding the "
                        f"threshold of {threshold}. Overloaded APs degrade performance for all clients."
                    ),
                    recommended_action=(
                        "Enable band steering and minimum RSSI. Tune cell sizes via TX power "
                        "or add additional APs in the coverage area."
                    ),
                    risk_level=RiskLevel.MEDIUM,
                    confidence_score=confidence,
                    rollback_hint="Restore previous band-steering and TX power settings.",
                    evidence={"mac": ap.mac, "client_count": ap.client_count},
                )
            )
    return results


def rule_stale_firmware(
    aps: list[AccessPoint],
    _clients: list[Client],
    _events: list[NetworkEvent],
    settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    catalog = get_firmware_catalog(settings)
    for ap in aps:
        if ap.state != DeviceState.CONNECTED:
            continue

        if not ap.platform_code:
            results.append(
                _make_recommendation(
                    rule_id="unknown_firmware_model",
                    severity=Severity.LOW,
                    affected_device=ap.name,
                    finding=f"Unknown AP model for firmware lookup ({ap.model})",
                    reasoning=(
                        f"AP {ap.name} has model '{ap.model}' which is not mapped to a Ubiquiti "
                        "platform code. Firmware upgrade cannot be automated until the mapping is added."
                    ),
                    recommended_action="Add model mapping or upgrade firmware manually via UniFi controller.",
                    risk_level=RiskLevel.LOW,
                    confidence_score=0.6,
                    rollback_hint="No automated rollback available for unknown models.",
                    evidence={"mac": ap.mac, "model": ap.model, "firmware": ap.firmware},
                )
            )
            continue

        latest_firmware = settings.optimizer_stale_firmware_baseline
        download_url: str | None = None
        lookup_error: str | None = None
        try:
            release = catalog.get_latest(ap.platform_code)
            latest_firmware = release.version
            download_url = release.download_url
        except FirmwareCatalogError as exc:
            lookup_error = str(exc)
            is_stale, latest_firmware = catalog.is_stale(ap.firmware, ap.platform_code)
            if not is_stale:
                continue
        else:
            is_stale = compare_firmware(ap.firmware, latest_firmware) < 0
            if not is_stale:
                continue

        results.append(
            _make_recommendation(
                rule_id="stale_firmware",
                severity=Severity.MEDIUM,
                affected_device=ap.name,
                finding=f"Outdated firmware ({ap.firmware}) on {ap.name}",
                reasoning=(
                    f"AP {ap.name} ({ap.model}) runs firmware {ap.firmware}, below latest "
                    f"{latest_firmware} for platform {ap.platform_code}. "
                    "Older firmware may lack security patches and RF improvements."
                ),
                recommended_action=(
                    f"Upgrade {ap.name} ({ap.model}) from {ap.firmware} to {latest_firmware} "
                    "during a maintenance window."
                ),
                risk_level=RiskLevel.MEDIUM,
                confidence_score=0.85 if download_url else 0.7,
                rollback_hint=(
                    "Firmware downgrade must be performed manually via the UniFi controller if "
                    "the upgrade causes issues."
                ),
                evidence={
                    "mac": ap.mac,
                    "model": ap.model,
                    "platform_code": ap.platform_code,
                    "firmware": ap.firmware,
                    "installed_firmware": ap.firmware,
                    "latest_firmware": latest_firmware,
                    "download_url": download_url,
                    "lookup_error": lookup_error,
                },
            )
        )
    return results


def rule_weak_rssi_cluster(
    aps: list[AccessPoint],
    clients: list[Client],
    _events: list[NetworkEvent],
    settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    threshold = settings.optimizer_weak_rssi_threshold
    min_clients = settings.optimizer_weak_rssi_min_clients
    by_ap: dict[str, list[Client]] = defaultdict(list)
    ap_names = {ap.mac: ap.name for ap in aps}
    for client in clients:
        if client.is_wired or client.ap_mac is None or client.rssi is None:
            continue
        if client.rssi < threshold:
            by_ap[client.ap_mac].append(client)
    for ap_mac, weak_clients in by_ap.items():
        if len(weak_clients) >= min_clients:
            ap_name = ap_names.get(ap_mac, ap_mac)
            avg_rssi = sum(c.rssi for c in weak_clients if c.rssi) / len(weak_clients)
            results.append(
                _make_recommendation(
                    rule_id="weak_rssi_cluster",
                    severity=Severity.MEDIUM,
                    affected_device=ap_name,
                    finding=f"{len(weak_clients)} clients with weak signal on {ap_name}",
                    reasoning=(
                        f"{len(weak_clients)} wireless clients on {ap_name} report RSSI "
                        f"below {threshold} dBm (avg {avg_rssi:.0f} dBm). Weak signal causes "
                        "low throughput and roaming issues."
                    ),
                    recommended_action=(
                        "Review AP placement and increase TX power if appropriate. "
                        "Consider adding an AP or adjusting antenna orientation."
                    ),
                    risk_level=RiskLevel.LOW,
                    confidence_score=0.82,
                    rollback_hint="Revert TX power changes to previous levels.",
                    evidence={
                        "ap_mac": ap_mac,
                        "weak_client_count": len(weak_clients),
                        "avg_rssi": round(avg_rssi, 1),
                        "sample_clients": [c.hostname or c.mac for c in weak_clients[:5]],
                    },
                )
            )
    return results


def rule_overlapping_2g(
    aps: list[AccessPoint],
    _clients: list[Client],
    _events: list[NetworkEvent],
    _settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    channels_in_use: dict[int, list[str]] = defaultdict(list)
    for ap in aps:
        if ap.state != DeviceState.CONNECTED:
            continue
        for radio in ap.radios:
            if radio.band.startswith("2.4") and radio.channel is not None:
                channels_in_use[radio.channel].append(ap.name)
    non_standard = {ch: names for ch, names in channels_in_use.items() if ch not in STANDARD_2G_CHANNELS}
    if non_standard:
        affected = sorted({name for names in non_standard.values() for name in names})
        results.append(
            _make_recommendation(
                rule_id="overlapping_2g",
                severity=Severity.HIGH,
                affected_device=", ".join(affected),
                finding="Non-standard 2.4 GHz channels detected (not 1/6/11 plan)",
                reasoning=(
                    f"APs use 2.4 GHz channels {sorted(non_standard.keys())} which overlap "
                    "with adjacent channels. Only channels 1, 6, and 11 are non-overlapping "
                    "in 2.4 GHz."
                ),
                recommended_action=(
                    "Reassign 2.4 GHz radios to channels 1, 6, or 11 in a staggered pattern "
                    "across the site."
                ),
                risk_level=RiskLevel.MEDIUM,
                confidence_score=0.90,
                rollback_hint="Restore previous 2.4 GHz channel assignments.",
                evidence={"channels_in_use": dict(channels_in_use), "non_standard": non_standard},
            )
        )
    return results


def rule_wide_2g_channel(
    aps: list[AccessPoint],
    _clients: list[Client],
    _events: list[NetworkEvent],
    _settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    for ap in aps:
        if ap.state != DeviceState.CONNECTED:
            continue
        for radio in ap.radios:
            if (
                radio.band.startswith("2.4")
                and radio.channel_width_mhz is not None
                and radio.channel_width_mhz > 20
            ):
                results.append(
                    _make_recommendation(
                        rule_id="wide_2g_channel",
                        severity=Severity.MEDIUM,
                        affected_device=ap.name,
                        finding=f"40 MHz channel width on 2.4 GHz ({ap.name})",
                        reasoning=(
                            f"AP {ap.name} uses {radio.channel_width_mhz} MHz width on 2.4 GHz. "
                            "Wide channels increase interference in the crowded 2.4 GHz band."
                        ),
                        recommended_action="Set 2.4 GHz channel width to 20 MHz for all APs.",
                        risk_level=RiskLevel.LOW,
                        confidence_score=0.88,
                        rollback_hint="Restore previous HT mode / channel width setting.",
                        evidence={
                            "mac": ap.mac,
                            "channel": radio.channel,
                            "channel_width_mhz": radio.channel_width_mhz,
                        },
                    )
                )
    return results


def rule_dfs_radar(
    aps: list[AccessPoint],
    _clients: list[Client],
    events: list[NetworkEvent],
    _settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    ap_names = {ap.mac: ap.name for ap in aps}
    dfs_events = [
        e
        for e in events
        if e.event_type == "radar_detected"
        or "radar" in e.message.lower()
        or "dfs" in e.message.lower()
    ]
    for event in dfs_events:
        device = ap_names.get(event.device_mac or "", event.device_mac or "site")
        results.append(
            _make_recommendation(
                rule_id="dfs_radar",
                severity=Severity.HIGH,
                affected_device=device,
                finding="DFS radar event detected",
                reasoning=(
                    f"Event: '{event.message}'. DFS channels require channel switches when "
                    "radar is detected, causing brief client disconnections."
                ),
                recommended_action=(
                    "Review 5 GHz channel plan. Consider using non-DFS channels (36-48, 149-165) "
                    "if radar events are frequent."
                ),
                risk_level=RiskLevel.MEDIUM,
                confidence_score=0.92,
                rollback_hint="Revert to previous 5 GHz channel assignment.",
                evidence={
                    "event_message": event.message,
                    "device_mac": event.device_mac,
                    "timestamp": event.timestamp.isoformat(),
                },
            )
        )
    for ap in aps:
        for radio in ap.radios:
            if radio.is_dfs and not any(e.device_mac == ap.mac for e in dfs_events):
                results.append(
                    _make_recommendation(
                        rule_id="dfs_radar",
                        severity=Severity.LOW,
                        affected_device=ap.name,
                        finding=f"DFS channel {radio.channel} in use on {ap.name}",
                        reasoning=(
                            f"AP {ap.name} operates on DFS channel {radio.channel}. "
                            "Monitor for radar-triggered channel switches."
                        ),
                        recommended_action=(
                            "Monitor DFS events. Consider non-DFS channels if disruptions occur."
                        ),
                        risk_level=RiskLevel.LOW,
                        confidence_score=0.70,
                        rollback_hint="Revert to previous channel if changed.",
                        evidence={"mac": ap.mac, "channel": radio.channel, "is_dfs": True},
                    )
                )
    return results


def rule_high_retry_rate(
    aps: list[AccessPoint],
    clients: list[Client],
    _events: list[NetworkEvent],
    settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    threshold = settings.optimizer_high_retry_threshold
    ap_names = {ap.mac: ap.name for ap in aps}
    by_ap_retries: dict[str, list[int]] = defaultdict(list)
    for client in clients:
        if client.is_wired or client.ap_mac is None or client.tx_retries is None:
            continue
        if client.tx_retries > threshold:
            by_ap_retries[client.ap_mac].append(client.tx_retries)
    for ap_mac, retries in by_ap_retries.items():
        ap_name = ap_names.get(ap_mac, ap_mac)
        avg_retries = sum(retries) / len(retries)
        results.append(
            _make_recommendation(
                rule_id="high_retry_rate",
                severity=Severity.MEDIUM,
                affected_device=ap_name,
                finding=f"High TX retry rate on {ap_name} ({len(retries)} clients affected)",
                reasoning=(
                    f"{len(retries)} clients on {ap_name} exceed retry threshold of {threshold}. "
                    f"Average retries: {avg_retries:.0f}. High retries indicate interference "
                    "or poor RF conditions."
                ),
                recommended_action=(
                    "Run interference analysis. Check for co-channel and adjacent-channel "
                    "interference. Review channel plan and physical obstacles."
                ),
                risk_level=RiskLevel.LOW,
                confidence_score=0.80,
                rollback_hint="No config change required for analysis; revert if channel changes made.",
                evidence={
                    "ap_mac": ap_mac,
                    "affected_clients": len(retries),
                    "avg_retries": round(avg_retries, 1),
                },
            )
        )
    for ap in aps:
        for radio in ap.radios:
            if radio.tx_retries is not None and radio.tx_retries > threshold:
                results.append(
                    _make_recommendation(
                        rule_id="high_retry_rate",
                        severity=Severity.MEDIUM,
                        affected_device=ap.name,
                        finding=f"High radio TX retries ({radio.tx_retries}) on {radio.band}",
                        reasoning=(
                            f"Radio on {ap.name} ({radio.band}) reports {radio.tx_retries} "
                            "TX retries, indicating RF quality issues."
                        ),
                        recommended_action="Analyze interference and adjust channel/power settings.",
                        risk_level=RiskLevel.LOW,
                        confidence_score=0.78,
                        rollback_hint="Revert channel/power if changes applied.",
                        evidence={
                            "mac": ap.mac,
                            "band": radio.band,
                            "tx_retries": radio.tx_retries,
                        },
                    )
                )
    return results


def rule_roaming_sticky(
    aps: list[AccessPoint],
    clients: list[Client],
    _events: list[NetworkEvent],
    settings: Settings,
) -> list[Recommendation]:
    results: list[Recommendation] = []
    ap_names = {ap.mac: ap.name for ap in aps}
    for client in clients:
        if client.is_wired or client.ap_mac is None:
            continue
        if (
            client.connected_seconds is not None
            and client.connected_seconds > 3600
            and client.snr is not None
            and client.snr < 15
            and client.rssi is not None
            and client.rssi < settings.optimizer_weak_rssi_threshold
        ):
            ap_name = ap_names.get(client.ap_mac, client.ap_mac)
            results.append(
                _make_recommendation(
                    rule_id="roaming_sticky",
                    severity=Severity.LOW,
                    affected_device=client.hostname or client.mac,
                    finding=f"Sticky client with poor signal on {ap_name}",
                    reasoning=(
                        f"Client {client.hostname or client.mac} has been connected for "
                        f"{client.connected_seconds}s with SNR {client.snr} dB and RSSI "
                        f"{client.rssi} dBm on {ap_name}. Client may not be roaming optimally."
                    ),
                    recommended_action=(
                        "Enable minimum RSSI and band steering. Tune roaming aggressiveness "
                        "or review coverage overlap between adjacent APs."
                    ),
                    risk_level=RiskLevel.LOW,
                    confidence_score=0.72,
                    rollback_hint="Restore previous minimum RSSI and roaming settings.",
                    evidence={
                        "client_mac": client.mac,
                        "ap_mac": client.ap_mac,
                        "connected_seconds": client.connected_seconds,
                        "snr": client.snr,
                        "rssi": client.rssi,
                    },
                )
            )
    return results


ALL_RULES: list[tuple[str, RuleFn]] = [
    ("ap_offline", rule_ap_offline),
    ("high_channel_util", rule_high_channel_util),
    ("client_overload", rule_client_overload),
    ("stale_firmware", rule_stale_firmware),
    ("weak_rssi_cluster", rule_weak_rssi_cluster),
    ("overlapping_2g", rule_overlapping_2g),
    ("wide_2g_channel", rule_wide_2g_channel),
    ("dfs_radar", rule_dfs_radar),
    ("high_retry_rate", rule_high_retry_rate),
    ("roaming_sticky", rule_roaming_sticky),
]


class OptimizerEngine:
    def __init__(self, client: UniFiClientProtocol, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    def _fetch_inventory(
        self,
    ) -> tuple[list[AccessPoint], list[Client], list[NetworkEvent]]:
        aps = self._client.get_access_points()
        clients = self._client.get_clients()
        events = self._client.get_events()
        return aps, clients, events

    def analyze(self) -> AnalysisResult:
        aps, clients, events = self._fetch_inventory()
        recommendations: list[Recommendation] = []
        rules_evaluated: list[str] = []
        for rule_id, rule_fn in ALL_RULES:
            rules_evaluated.append(rule_id)
            hits = rule_fn(aps, clients, events, self._settings)
            recommendations.extend(hits)
            if hits:
                logger.info(
                    "Optimizer rule matched",
                    extra={"extra_fields": {"rule_id": rule_id, "hits": len(hits)}},
                )
        severity_order = {
            Severity.CRITICAL: 0,
            Severity.HIGH: 1,
            Severity.MEDIUM: 2,
            Severity.LOW: 3,
        }
        recommendations.sort(key=lambda r: (severity_order[r.severity], -r.confidence_score))
        return AnalysisResult(
            analyzed_at=datetime.now(),
            source=self._client.source,
            recommendations=recommendations,
            rules_evaluated=rules_evaluated,
        )

    def build_report(self) -> OptimizerReport:
        analysis = self.analyze()
        aps = self._client.get_access_points()
        clients = self._client.get_clients()
        offline = sum(1 for ap in aps if ap.state != DeviceState.CONNECTED)
        by_severity: dict[str, int] = defaultdict(int)
        for rec in analysis.recommendations:
            by_severity[rec.severity.value] += 1
        summary = ReportSummary(
            total_aps=len(aps),
            total_clients=len(clients),
            offline_aps=offline,
            recommendations_by_severity=dict(by_severity),
        )
        top = analysis.recommendations[:10]
        return OptimizerReport(
            generated_at=datetime.now(),
            source=analysis.source,
            summary=summary,
            top_findings=top,
            recommendations=analysis.recommendations,
        )
