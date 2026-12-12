"""Check the local showcase prerequisites without launching a model call."""
from __future__ import annotations

import argparse
import importlib.util
import json
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_MODULES = ("dotenv", "fastapi", "httpx", "networkx", "uvicorn")
ARCHIVE = (
    "data/final_forecast/forecast.json",
    "data/final_forecast/history.json",
    "data/final_forecast/outcomes.json",
)
ASSET = ("site/index.html", "site/app.js", "site/style.css", "site/research-chat.js")
RESEARCH = (
    "data/final_graph/graph.json", "data/final_graph/filing_financials.json",
    "data/final_forecast/filing_forecast_experiment.json",
)


def check_archive(root: Path) -> tuple[str | None, list[str]]:
    errors = []
    archive = []
    for name in (*ARCHIVE, *RESEARCH, *ASSET):
        path = root / name
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"Missing showcase file: {name}")
        elif name in ARCHIVE:
            try:
                archive.append(json.loads(path.read_bytes()))
            except (ValueError, OSError):
                errors.append(f"Unreadable forecast archive: {name}")
    if len(archive) != len(ARCHIVE):
        return None, errors
    keys = ("build_id", "market_as_of", "horizon")
    stamps = [tuple(item.get(key) for key in keys) for item in archive]
    if not stamps[0][0] or not stamps[0][1] or stamps[0][2] != 5 or any(stamp != stamps[0] for stamp in stamps[1:]):
        errors.append("The forecast, price history and settlement files do not match. Re-sync the branch.")
        return None, errors
    return str(stamps[0][1]), errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        print("Python 3.11+ is required.", file=sys.stderr)
        return 1
    if not 1 <= args.port <= 65535:
        parser.error("--port must be from 1 to 65535.")
    missing = tuple(name for name in REQUIRED_MODULES if importlib.util.find_spec(name) is None)
    archive_date, errors = check_archive(ROOT)
    if missing:
        errors.append("Missing runtime modules: " + ", ".join(missing))
        errors.append(r"Run .\start.ps1 -Setup, or install code/requirements-lock.txt.")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", args.port))
    except OSError:
        errors.append(rf"Local port {args.port} is in use or unavailable. Choose a free port with .\start.ps1 -Port 8017.")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Local files and dependencies verified. Market archive ends {archive_date}. No model request was made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
