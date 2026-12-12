"""Rebuild the separate Tencent close snapshot. Never overwrite frozen forecasts."""
import argparse
import json
import math
from pathlib import Path
from urllib.request import urlopen
from datetime import date

DATA = Path(__file__).resolve().parents[1] / "data"
PAIRS = {
    "688981.SH": "00981.HK",
    "688347.SH": "01347.HK",
    "688385.SH": "01385.HK",
}


def build(cache=None):
    companies = json.loads((DATA / "final_graph/research_graph.json").read_text("utf8"))["companies"]
    series = {}
    for symbol in [c["symbol"] for c in companies] + list(PAIRS.values()):
        ticker = symbol[-2:].lower() + symbol.split(".")[0]
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={ticker},day,2025-01-01,2026-12-11,600,qfq"
        if cache:
            raw = (cache / (ticker + ".json")).read_bytes()
        else:
            with urlopen(url, timeout=30) as response:
                raw = response.read()
        data = json.loads(raw)["data"][ticker]
        field = "qfqday" if data.get("qfqday") else "day"
        bars = [[date.fromisoformat(r[0]).isoformat(), float(r[2])] for r in data[field]]
        days = [d for d, _ in bars]
        if (len(days) < 400 or days != sorted(set(days)) or days[0] < "2025-01-01"
                or days[-1] != "2026-12-11" or any(not math.isfinite(p) or p <= 0 for _, p in bars)):
            raise ValueError(symbol)
        series[symbol] = dict(url=url, field=field, closes=bars)
    out = DATA / "rotation.json"
    out.write_text(json.dumps(dict(snapshot=date.today().isoformat(), pairs=PAIRS, series=series),
                              separators=(",", ":")), encoding="utf8")
    print(len(series), sum(len(v["closes"]) for v in series.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    build(parser.parse_args().cache)
