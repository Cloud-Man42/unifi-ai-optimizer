"""Ensure monitoring settings exist in the server .env file."""

from __future__ import annotations

from pathlib import Path

ENV_PATH = Path(".env")
DEFAULTS = {
    "MONITORING_ENABLED": "true",
    "MONITORING_INTERVAL_SECONDS": "60",
    "MONITORING_HISTORY_PATH": "storage/monitoring_history.json",
    "MONITORING_MAX_SAMPLES": "120",
}


def main() -> None:
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    existing = {}
    for line in lines:
        if "=" in line and not line.strip().startswith("#"):
            key, value = line.split("=", 1)
            existing[key.strip()] = value.strip()

    changed = False
    for key, value in DEFAULTS.items():
        if key not in existing:
            lines.append(f"{key}={value}")
            changed = True
            print(f"added {key}={value}")

    if changed:
        ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("updated .env")
    else:
        print("monitoring settings already present")


if __name__ == "__main__":
    main()
