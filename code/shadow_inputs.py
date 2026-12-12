"""Import and verify snapshots of official SSE and SZSE daily quotes. Offline by default."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import urlparse

from audit_signal_stress import require
from forward_receipt import SHANGHAI, digest
from shadow_model import BASE, TRIAL, END, read_archive

FORMAT = "fingragh-shadow-closes-v1"
DAYS = 20


def source_url(symbol, count=50):
    code = symbol[:6]
    if symbol.endswith(".SH"):
        return f"https://yunhq.sse.com.cn:32042/v1/sh1/dayk/{code}?begin=-{count}&end=-1"
    return f"https://www.szse.cn/api/market/ssjjhq/getHistoryData?marketId=1&code={code}&cycleType=32"


def source_rows(symbol, raw):
    obj = json.loads(raw)
    if symbol.endswith(".SZ"):
        require(obj["code"] == "0" and obj["data"]["code"] == symbol[:6], f"{symbol}: issuer mismatch")
        for r in obj["data"]["picupdata"]:
            yield r[0], float(r[2]), float(r[3]), float(r[4]), float(r[7])
    else:
        require(obj["code"] == symbol[:6], f"{symbol}: issuer mismatch")
        for r in obj["kline"]:
            day = datetime.strptime(str(r[0]), "%Y%m%d").date().isoformat()
            yield day, float(r[4]), float(r[3]), float(r[2]), float(r[5])


def sessions(start, end):
    """All weekdays for this specific short Nov–Dec interval. Never infer future holidays."""
    d = date.fromisoformat(start)
    while d.isoformat() <= end:
        if d.weekday() < 5:
            yield d.isoformat()
        d += timedelta(days=1)


def canonical_dates(days):
    require(days and days[0] == TRIAL and sorted(set(days)) == days and
            all(date.fromisoformat(d).weekday() < 5 and date.fromisoformat(d).isoformat() == d for d in days),
            "invalid extension calendar")
    require([d for d in days if d <= END] == list(sessions(TRIAL, min(END, days[-1]))),
            "unexpected gap in the locked study calendar")


def pack(root: Path, calendar, history):
    """Take only dated closes and compact market warnings; raw responses stay local."""
    canonical_dates(calendar)
    output = {}
    overlap = history["calendar"][-DAYS:]
    for symbol in sorted(history["series"]):
        source = root / symbol
        if not source.exists():
            continue  # Count omissions explicitly in validate().
        receipt = json.loads((root / (symbol + ".receipt")).read_bytes())
        raw = source.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == receipt["sha256"], f"{symbol}: source hash")
        require(receipt["actual"] == receipt["url"], f"{symbol}: unexpected redirect")
        quotes, flags = {}, {}
        for day, close, low, high, volume in source_rows(symbol, raw):
            if not overlap[0] <= day <= calendar[-1]:
                continue
            require(day not in quotes and day in overlap + calendar, f"{symbol}: calendar conflict {day}")
            require(math.isfinite(low) and math.isfinite(high) and 0 < low <= close <= high
                    and math.isfinite(volume) and volume >= 0, f"{symbol}: invalid bar")
            if volume == 0:
                flags[day] = "no_volume"
            elif low == high:
                flags[day] = "one_price"
            quotes[day] = close
        output[symbol] = {"url": receipt["url"], "retrieved": receipt["retrieved"],
                          "response_sha256": receipt["sha256"], "bars": [quotes.get(d) for d in overlap + calendar],
                          "flags": flags}
    return {"schema": FORMAT, "source_basis": "exchange_reported_close_no_total_return_adjustment",
            "overlap": overlap, "calendar": calendar, "series": output}


def validate(snapshot, expected, history, through):
    """Only inspect price values through the signal cutoff. Eligibility must not depend on the future."""
    require(expected == digest(snapshot), "extension digest does not match external commitment")
    require(snapshot["schema"] == FORMAT and
            snapshot["source_basis"] == "exchange_reported_close_no_total_return_adjustment",
            "unknown close basis")
    overlap = history["calendar"][-DAYS:]
    require(overlap == snapshot["overlap"] and overlap[-1] == BASE, "overlap changed")
    dates = snapshot["calendar"]
    canonical_dates(dates)
    require(through in dates, "date not present in supplied calendar")
    window = dates[:dates.index(through) + 1]
    require(set(snapshot["series"]) <= set(history["series"]), "unexpected stock")
    combined, issues, excluded, isolated = {}, {}, {}, {}
    for symbol, original in sorted(history["series"].items()):
        entry = snapshot["series"].get(symbol)
        if not entry:
            excluded[symbol] = "no_source"
            continue
        # Restrict receipts to issuer-specific exchange endpoints. A digest is not an attestation.
        uri = entry["url"]
        host = urlparse(uri).hostname
        require(host in {"yunhq.sse.com.cn", "www.szse.cn"} and
                any(uri == source_url(symbol, n) for n in (50, 100, 150, 200)), f"{symbol}: source URL")
        captured = datetime.fromisoformat(entry["retrieved"])
        require(captured.tzinfo is not None and captured.astimezone(SHANGHAI).date().isoformat() >= through,
                f"{symbol}: impossible source timestamp")
        sha = entry["response_sha256"]
        require(len(sha) == 64 and all(c in "0123456789abcdef" for c in sha), f"{symbol}: bad digest")
        p = entry["bars"]
        require(len(p) == DAYS + len(dates), f"{symbol}: wrong bar count")
        orig = dict(original)
        if any(orig.get(d) is None or p[i] != orig.get(d) for i, d in enumerate(overlap)):
            # Do not splice incompatible prices. Only a complete 21-session NEW window
            # may later qualify this security, irrespective of any future outcome.
            isolated[symbol] = [d for i, d in enumerate(overlap) if p[i] != orig.get(d)]
            combined[symbol] = []
            if len(window) < 21:
                excluded[symbol] = "overlap_mismatch_or_missing"
        else:
            combined[symbol] = list(original)
        last = p[DAYS - 1]
        for d, close in zip(window, p[DAYS:]):
            mark = entry["flags"].get(d)
            require(mark in (None, "no_volume", "one_price"), "unknown quote flag")
            if close is None or mark == "no_volume":
                issues.setdefault(d, {})[symbol] = "missing_or_no_volume"
                last = None
                continue
            require(type(close) in (float, int) and math.isfinite(close) and close > 0, f"{symbol}: bad close")
            threshold = .20 if symbol.startswith(("300", "301", "688")) else .10
            if mark == "one_price":
                issues.setdefault(d, {})[symbol] = "one_price"
            elif last is None:
                issues.setdefault(d, {})[symbol] = "gap_before_quote"
            elif abs(close / last - 1) >= threshold - .001:
                issues.setdefault(d, {})[symbol] = "limit_or_action_check"
            last = close
            combined[symbol].append([d, close])
    return {"calendar": history["calendar"] + window, "series": combined, "market_as_of": through,
            "schema_version": "fingragh-shadow-history-v1",
            "adjustment": snapshot["source_basis"], "excluded": excluded, "issues": issues, "isolated": isolated}
