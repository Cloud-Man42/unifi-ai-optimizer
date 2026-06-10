"""Probe UniFi endpoints that may expose channel utilization."""

from __future__ import annotations

import json

from app.config import Settings
from app.controllers import ControllerStore
from app.unifi_client import create_unifi_client

ENDPOINTS = [
    "stat/current-channel",
    "stat/spectrum",
    "stat/report/hourly.ap",
    "stat/report/daily.ap",
    "stat/health",
    "stat/radio",
]


def _pick_live_controller(store: ControllerStore):
    controllers = [c for c in store.list_controllers() if c.enabled and not c.mock_mode]
    if not controllers:
        raise SystemExit("No enabled live controllers found in storage/controllers.json")
    return controllers[0]


def main() -> None:
    store = ControllerStore(Settings())
    controller = _pick_live_controller(store)
    settings = store.settings_for(controller.id)
    client = create_unifi_client(settings)
    print(f"Controller: {controller.name}")
    client.login()
    try:
        for endpoint in ENDPOINTS:
            print(f"\n--- {endpoint} ---")
            try:
                data = client._request("GET", client._site_path(endpoint))  # noqa: SLF001
            except Exception as exc:
                print("error:", exc)
                continue
            if isinstance(data, dict):
                payload = data.get("data", data)
            else:
                payload = data
            if isinstance(payload, list):
                print(f"items={len(payload)}")
                if payload:
                    sample = payload[0]
                    if isinstance(sample, dict):
                        print("keys:", sorted(sample.keys())[:40])
                        print(json.dumps(sample, indent=2)[:1200])
            elif isinstance(payload, dict):
                print("keys:", sorted(payload.keys())[:40])
                print(json.dumps(payload, indent=2)[:1200])
            else:
                print(type(payload), str(payload)[:300])
    finally:
        client.logout()


if __name__ == "__main__":
    main()
