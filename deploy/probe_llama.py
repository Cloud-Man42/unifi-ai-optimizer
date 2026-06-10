"""Read-only probe for local Llama/Ollama runtimes on the deployment host."""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request


KEYWORDS = ("llama", "ollama", "gguf", "llamacpp")
COMMON_ENDPOINTS = (
    "http://localhost:11434/api/tags",
    "http://127.0.0.1:11434/api/tags",
    "http://localhost:8000/health",
    "http://localhost:8000/v1/models",
    "http://localhost:8080/health",
    "http://localhost:8080/v1/models",
    "http://localhost:8081/health",
    "http://localhost:8081/v1/models",
)


def run(command: list[str]) -> str:
    try:
        return subprocess.check_output(command, text=True, stderr=subprocess.STDOUT, timeout=5)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return str(exc)


def main() -> None:
    print("binaries")
    for name in ("ollama", "llama-server", "llama-cli", "llama"):
        print(f"{name}={shutil.which(name) or 'not found'}")

    print("\nprocesses")
    ps_output = run(["ps", "-eo", "pid,comm,args"])
    for line in ps_output.splitlines():
        if any(keyword in line.lower() for keyword in KEYWORDS):
            print(line)

    print("\nservices")
    units = run(["systemctl", "list-units", "--all", "--no-pager", "--plain"])
    for line in units.splitlines():
        if any(keyword in line.lower() for keyword in KEYWORDS):
            print(line)

    user_units = run(["systemctl", "--user", "list-units", "--all", "--no-pager", "--plain"])
    for line in user_units.splitlines():
        if any(keyword in line.lower() for keyword in KEYWORDS):
            print(line)

    print("\nlistening_ports")
    ports = run(["ss", "-ltnp"])
    for line in ports.splitlines():
        if any(port in line for port in (":11434", ":8000", ":8080", ":8081")):
            print(line)

    print("\nhttp_endpoints")
    for endpoint in COMMON_ENDPOINTS:
        try:
            with urllib.request.urlopen(endpoint, timeout=3) as response:
                body = response.read(500).decode("utf-8", errors="replace")
                print(f"{endpoint} -> {response.status} {body}")
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"{endpoint} -> unavailable: {exc}")


if __name__ == "__main__":
    main()
