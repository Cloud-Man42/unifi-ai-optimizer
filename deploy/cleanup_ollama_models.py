"""List or clean incomplete Ollama model files.

Usage:
  python cleanup_ollama_models.py list
  python cleanup_ollama_models.py clean
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


ROOT = Path("/usr/share/ollama/.ollama/models")


def list_files() -> None:
    if not ROOT.exists():
        print(f"{ROOT} does not exist")
        return
    files = sorted(
        [path for path in ROOT.rglob("*") if path.is_file()],
        key=lambda path: path.stat().st_size,
        reverse=True,
    )
    for path in files[:30]:
        print(f"{path.stat().st_size}\t{path}")
    print(f"total={sum(path.stat().st_size for path in files)}")


def clean() -> None:
    for child in ("blobs", "manifests"):
        path = ROOT / child
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True, exist_ok=True)
        print(f"cleaned={path}")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "list"
    if command == "list":
        list_files()
    elif command == "clean":
        clean()
        list_files()
    else:
        raise SystemExit(f"unknown command: {command}")
