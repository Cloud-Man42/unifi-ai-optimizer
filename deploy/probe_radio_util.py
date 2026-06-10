"""Probe live UniFi radio fields for channel utilization data."""

from __future__ import annotations

import json

from app.config import Settings
from app.controllers import ControllerStore
from app.unifi_client import create_unifi_client


def main() -> None:
    store = ControllerStore(Settings())
    for controller in store.list_controllers():
        if not controller.enabled or controller.mock_mode:
            continue
        settings = store.settings_for(controller.id)
        client = create_unifi_client(settings)
        print(f"\n=== {controller.name} ({controller.base_url}) ===")
        try:
            if not settings.unifi_mock_mode:
                client.login()
            data = client._request("GET", client._site_path("stat/device"))  # noqa: SLF001
            devices = data.get("data", []) if isinstance(data, dict) else data
            for device in devices:
                if not isinstance(device, dict):
                    continue
                model = str(device.get("model", ""))
                if device.get("type") != "uap" and "uap" not in model.lower() and "u6" not in model.lower():
                    continue
                print(f"AP {device.get('name')} model={model}")
                for radio in device.get("radio_table") or []:
                    if not isinstance(radio, dict):
                        continue
                    interesting = {
                        key: radio.get(key)
                        for key in radio
                        if any(
                            token in key.lower()
                            for token in (
                                "cu",
                                "air",
                                "util",
                                "sat",
                                "load",
                                "busy",
                                "chan",
                                "band",
                                "retry",
                                "tx",
                                "rx",
                                "sta",
                            )
                        )
                        or key in {"channel", "ht", "radio", "name"}
                    }
                    print(json.dumps(interesting, indent=2))
        finally:
            if not settings.unifi_mock_mode:
                try:
                    client.logout()
                except Exception:
                    pass


if __name__ == "__main__":
    main()
