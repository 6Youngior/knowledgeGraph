"""Collect provider-defined A-share main net flows in CNY."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import math
from pathlib import Path
import subprocess

DATA = Path(__file__).resolve().parents[1] / "data"
URL = ("https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?lmt=60&klt=101"
       "&secid={}&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63")


def fetch(symbol):
    secid = ("1." if symbol.endswith(".SH") else "0.") + symbol[:6]
    url = URL.format(secid)
    raw = subprocess.check_output(["curl", "-fsSL", "--retry", "2", "--max-time", "20", url])
    data = json.loads(raw)["data"]
    if data["code"] != symbol[:6]:
        raise ValueError(symbol)
    rows = {}
    for line in data["klines"]:
        day, net, _, _, large, xl, *_ = line.split(",")
        value = float(net)
        if not math.isfinite(value) or abs(value-float(large)-float(xl)) > 5000:
            raise ValueError(line)
        rows[date.fromisoformat(day).isoformat()] = value
    return dict(url=url, net=rows)


if __name__ == "__main__":
    stocks = json.loads((DATA/"final_graph/research_graph.json").read_text("utf8"))["companies"]
    symbols = [c["symbol"] for c in stocks]
    with ThreadPoolExecutor(3) as pool:
        series = dict(zip(symbols, pool.map(fetch, symbols)))
    print(len(series), sum(len(v["net"]) for v in series.values()))
    (DATA/"flows.json").write_text(json.dumps(dict(snapshot=date.today().isoformat(), series=series)), "utf8")
