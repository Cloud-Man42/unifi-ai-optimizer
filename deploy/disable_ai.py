from pathlib import Path


path = Path(".env")
lines = path.read_text(encoding="utf-8").splitlines()
updates = {"AI_ENABLED": "false"}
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
