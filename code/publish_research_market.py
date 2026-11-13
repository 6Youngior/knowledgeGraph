"""Publish a bounded close-price sample from the audited market collection.

The optional Qlib installation is not needed to read or regenerate this bundle.
The bundle is a current adjusted-price observation, not a historical vintage.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def publish(source: Path, output: Path, *, sessions: int = 300):
    source, output = Path(source).resolve(), Path(output).resolve()
    if isinstance(sessions, bool) or not 253 <= sessions <= 1500:
        raise ValueError("sessions must be between 253 and 1500")
    original = (source / "manifest.json").read_bytes()
    manifest = json.loads(original)
    if manifest.get("schema_version") != "prices-batch-v1":
        raise ValueError("unsupported source manifest")
    selected = sorted((s for s in manifest["series"] if s["adjustment"] == "qfq"),
                      key=lambda s: s["symbol"])
    if not selected or len({s["symbol"] for s in selected}) != len(selected):
        raise ValueError("missing or repeated securities")
    rows, series = [], []
    for item in selected:
        path = (source / item["relative_path"]).resolve()
        if not path.is_relative_to(source):
            raise ValueError("source file escapes collection")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["file_sha256"]:
            raise ValueError("source price hash mismatch")
        captured = datetime.fromisoformat(item["retrieved_at"].replace("Z", "+00:00"))
        if captured.tzinfo is None:
            raise ValueError("capture time needs a timezone")
        available = captured.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
        prices = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        dates = [r["date"] for r in prices]
        if (len(prices) != item["rows"] or dates != sorted(set(dates))
                or any(date.fromisoformat(d).isoformat() != d for d in dates)):
            raise ValueError("source calendar mismatch")
        for row in prices:
            close = float(row["close"])
            if not math.isfinite(close) or close <= 0:
                raise ValueError("invalid source close")
        prices = prices[-sessions:]
        rows.extend({"symbol": item["symbol"], "date": r["date"], "close": r["close"]}
                    for r in prices)
        series.append({"symbol": item["symbol"], "company": item["company"],
                       "adjustment": "qfq", "source_url": item["source_url"],
                       "source_sha256": item["file_sha256"], "retrieved_at": item["retrieved_at"],
                       "available_at": available, "data_start": prices[0]["date"],
                       "data_end": prices[-1]["date"], "rows": len(prices)})
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=["symbol", "date", "close"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = buffer.getvalue().encode("utf-8")
    published = {"schema_version": "research-market-v1",
                 "available_at": max(s["available_at"] for s in series),
                 "prices_file": "prices.csv", "prices_sha256": hashlib.sha256(content).hexdigest(),
                 "source_manifest_sha256": hashlib.sha256(original).hexdigest(),
                 "sessions_per_security": sessions, "rows": len(rows), "series": series,
                 "note": "当前前复权快照，仅用于已发生行情比较；未重建历史复权版本。"}
    output.mkdir(parents=True, exist_ok=True)
    (output / "prices.csv").write_bytes(content)
    (output / "manifest.json").write_text(
        json.dumps(published, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return published


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sessions", type=int, default=300)
    args = parser.parse_args()
    result = publish(args.source, args.output, sessions=args.sessions)
    print(json.dumps({"securities": len(result["series"]), "rows": result["rows"],
                      "available_at": result["available_at"]}, ensure_ascii=False))
