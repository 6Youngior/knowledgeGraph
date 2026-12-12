"""Optional, manual download of exchange bars for the fixed 38 issuers; no brokerage."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.request import HTTPRedirectHandler, build_opener

from audit_signal_stress import require
from forward_receipt import save_new
from shadow_inputs import source_rows, source_url
from shadow_model import read_archive


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def capture(directory, symbol, *, size=200, opener=None):
    """Only fixed exchanges. Never accept arbitrary hostnames, credentials or output paths from a response."""
    url = source_url(symbol, size)
    opener = opener or build_opener(NoRedirect())
    with opener.open(url, timeout=75) as response:
        require(response.geturl() == url and response.status == 200, "unexpected exchange response")
        raw = response.read(2_000_001)
        require(0 < len(raw) <= 2_000_000, "suspicious response size")
        rows = list(source_rows(symbol, raw))
        require(len(rows) >= 21, "insufficient quoted history")
        meta = {"url": url, "actual": response.geturl(), "sha256": hashlib.sha256(raw).hexdigest(),
                "server_date": response.headers.get("Date"), "retrieved": datetime.now(timezone.utc).isoformat()}
    with (directory / symbol).open("xb") as output:
        output.write(raw)
    save_new(directory / (symbol + ".receipt"), meta)
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new local directory, never your repo data folder")
    parser.add_argument("--count", type=int, choices=[50, 100, 150, 200], default=200,
                        help="SSE lookback; SZSE uses the daily series returned by the exchange")
    args = parser.parse_args()
    graph, _ = read_archive()
    args.out.mkdir(parents=True, exist_ok=False)
    for symbol in sorted(graph.companies):
        n = capture(args.out, symbol, size=args.count)
        print(symbol, n, flush=True)
        time.sleep(1)


if __name__ == "__main__":
    main()
