"""Check the local showcase prerequisites without launching a model call."""
from __future__ import annotations

import argparse
from importlib import import_module
import json
import socket
import sys
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_MODULES = ("dotenv", "fastapi", "httpx", "networkx", "uvicorn")
ARCHIVE = (
    "data/final_forecast/forecast.json",
    "data/final_forecast/history.json",
    "data/final_forecast/outcomes.json",
)
ASSET = (
    "site/index.html", "site/style.css", "site/desk.css", "site/results.css",
    "site/chat.html", "site/chat.css", "site/chat-markdown.js",
    "site/vendor/marked.umd.js", "site/vendor/purify.min.js",
    "site/ink.js", "site/desk.js", "site/results.js", "site/research-chat.js",
    "site/ledger.js", "site/app.js", "site/profit-case.js", "site/ai-atlas.js", "site/optical.js", "site/optical.css",
    "site/fonts/fraunces.woff2", "site/fonts/fraunces-italic.woff2",
    "site/fonts/research-serif-sc.woff2", "site/fonts/plex-mono.woff2",
)
RESEARCH = (
    "data/final_graph/graph.json", "data/final_graph/filing_financials.json",
    "data/final_graph/research_graph.json", "data/final_graph/peer_disclosures.json",
    "data/final_graph/industry_refresh.json", "data/final_forecast/filing_forecast_experiment.json",
    # Homepage ledger: event path, archived shadow study and the RAG audit with its inputs.
    "data/knowledge_graph.json", "data/sources.json", "data/universe.json",
    "data/ai_atlas/references.json", "data/ai_atlas/disclosures.json",
    "code/ai_atlas.py", "code/industry_evidence.py", "code/profit_case.py",
    "data/shadow_trial/frozen_model.json", "data/shadow_trial/public_signals.json",
    "data/shadow_trial/public_result.json", "data/final_benchmark/rag_pair_audit.json",
    "data/final_benchmark/workflow_results.json", "data/final_benchmark/tasks.json",
    "data/final_benchmark/peer_financial_results.json", "data/corpus/documents.jsonl", "data/optical_events/events.json", "data/optical_events/relations.json",
)


def reject_constant(value: str):
    raise ValueError("non-finite JSON number")


def archive_stamp(path: Path) -> tuple[str, str, int]:
    # Match ForecastReplay's size limit and shallow file contract; no model or server imports.
    if path.stat().st_size > 24_000_000:
        raise ValueError("archive too large")
    doc = json.loads(path.read_bytes(), parse_constant=reject_constant)
    schema = "fingraph-forecast-outcomes-v1" if path.name == "outcomes.json" else "fingraph-forecast-v1"
    if not isinstance(doc, dict) or doc.get("schema_version") != schema:
        raise ValueError("unsupported archive format")
    build, day, horizon = doc.get("build_id"), doc.get("market_as_of"), doc.get("horizon")
    if (not isinstance(build, str) or not build.strip() or not isinstance(day, str)
            or date.fromisoformat(day).isoformat() != day or type(horizon) is not int or horizon != 5):
        raise ValueError("invalid archive metadata")
    fields = {"calendar": list, "series": dict} if path.name == "history.json" else {"dates": dict}
    for key, kind in fields.items():
        if not isinstance(doc.get(key), kind) or not doc[key]:
            raise ValueError(f"invalid or empty {key}")
    return build, day, horizon


def check_archive(root: Path) -> tuple[str | None, list[str]]:
    errors = []
    stamps = []
    for name in (*ARCHIVE, *RESEARCH, *ASSET):
        path = root / name
        try:
            if not path.is_file() or path.stat().st_size == 0:
                errors.append(f"Missing or empty showcase file: {name}")
            elif name in ARCHIVE:
                stamps.append(archive_stamp(path))
        except OSError:
            errors.append(f"Unreadable showcase file: {name}")
        except (ValueError, RecursionError):
            errors.append(f"Invalid forecast archive: {name}. Re-sync the branch.")
    if len(stamps) != len(ARCHIVE):
        return None, errors
    if any(stamp != stamps[0] for stamp in stamps[1:]):
        errors.append("The forecast, price history and settlement files do not match. Re-sync the branch.")
        return None, errors
    return stamps[0][1], errors


def check_runtime() -> list[str]:
    errors = []
    missing = []
    for name in REQUIRED_MODULES:
        # A discoverable package can still fail to import, e.g. a missing native dependency.
        try:
            import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name == name:
                missing.append(name)
            else:
                errors.append(f"Cannot import {name}: missing dependency {exc.name}.")
        except Exception as exc:
            errors.append(f"Cannot import {name} ({type(exc).__name__}).")
    if missing:
        errors.append("Missing runtime modules: " + ", ".join(missing))
    # Windows often needs the tzdata wheel; Unix may already provide these zones.
    for zone in ("Asia/Shanghai", "Asia/Hong_Kong"):
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, OSError, ValueError):
            errors.append(f"Time zone unavailable: {zone}. Check the tzdata installation.")
    if errors:
        errors.append(r"Run .\start.ps1 -Setup -Check, or install code/requirements-lock.txt.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        print("Python 3.11+ is required.", file=sys.stderr)
        return 1
    if not 1 <= args.port <= 65535:
        parser.error("--port must be from 1 to 65535.")
    archive_date, errors = check_archive(ROOT)
    errors.extend(check_runtime())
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
