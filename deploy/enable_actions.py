from pathlib import Path


path = Path(".env")
lines = path.read_text(encoding="utf-8").splitlines()
updates = {
    "ACTIONS_ENABLED": "true",
    "ACTIONS_REQUIRE_APPROVAL": "true",
    "ACTION_AUDIT_PATH": "storage/action_audit.json",
    "BACKUP_DIR": "storage/backups",
}
seen: set[str] = set()
updated: list[str] = []

for line in lines:
    key = line.split("=", 1)[0] if "=" in line else None
    if key in updates:
        updated.append(f"{key}={updates[key]}")
        seen.add(key)
    else:
        updated.append(line)

for key, value in updates.items():
    if key not in seen:
        updated.append(f"{key}={value}")

path.write_text("\n".join(updated) + "\n", encoding="utf-8")
