"""Deep probe for utilization-related UniFi fields."""

from __future__ import annotations

import json

from app.config import Settings
from app.controllers import ControllerStore
from app.unifi_client import create_unifi_client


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
    client.login()
    try:
        sta = client._request("GET", client._site_path("stat/sta"))  # noqa: SLF001
        stations = sta.get("data", []) if isinstance(sta, dict) else sta
        print(f"stations={len(stations)}")
        if stations:
            sample = stations[0]
            keys = [k for k in sample if any(t in k.lower() for t in ("air", "cu", "util", "retry", "rate", "bytes", "signal", "radio", "channel", "ap"))]
            print("sta keys:", keys)
            print(json.dumps({k: sample.get(k) for k in keys}, indent=2))

        hourly = client._request("GET", client._site_path("stat/report/hourly.ap"))  # noqa: SLF001
        rows = hourly.get("data", []) if isinstance(hourly, dict) else hourly
        print(f"\nhourly rows={len(rows)}")
        if rows:
            row = rows[0]
            print(json.dumps(row, indent=2)[:2000])

        device = client._request("GET", client._site_path("stat/device"))  # noqa: SLF001
        devices = device.get("data", []) if isinstance(device, dict) else device
        ap = next(d for d in devices if d.get("type") == "uap")
        keys = [k for k in ap if any(t in k.lower() for t in ("cu", "air", "util", "sat", "bytes", "load", "busy", "retry"))]
        print("\ndevice util keys:", keys)
        print(json.dumps({k: ap.get(k) for k in keys}, indent=2))
        if "vap_table" in ap:
            print("vap_table sample:", json.dumps(ap["vap_table"][0], indent=2)[:800])
        if "radio_table_stats" in ap:
            print("radio_table_stats:", json.dumps(ap["radio_table_stats"], indent=2)[:800])
        for extra in ("radio_table_stats", "scan_table", "spectrum_table", "stat"):
            if extra in ap:
                print(extra, json.dumps(ap[extra], indent=2)[:800])
    finally:
        client.logout()


if __name__ == "__main__":
    main()
