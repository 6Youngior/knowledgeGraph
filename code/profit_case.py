"""Post-selected historical teaching example. Never used by the agent or ranking tools."""
from __future__ import annotations

from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path

DIGEST = {
    "forecast": "88f10fea4acdd955dba1d2ad84b3093506447be9b4bd1eb2ecbaac6687bcfad5",
    "history": "f7c8955ed45666c6b82f35df03b9b0388fb59a97d31c2f0bfb4e46e94ac3df72",
    "outcomes": "b8d6efb120fc8d812668fedb5e158dfc4da3efeeb7d4460a4f57f2fe740be55f",
}
NAMES = ("寒武纪", "科大讯飞", "中科曙光", "浪潮信息", "海光信息")
CASE = "2026-04-07"


def _archive(data: Path, key: str):
    # Accept a Windows checkout, but never silently reselect a winner after an update.
    raw = (data / "final_forecast" / (key + ".json")).read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != DIGEST[key]:
        raise ValueError("案例归档版本不匹配")
    return json.loads(raw)


def _fee(amount: D) -> D:
    return max(D("5"), amount / 1000).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _trade(row, prices, window):
    symbol = row["symbol"]
    dates = window["future_dates"]
    quotes = dict(prices[symbol])
    start, buy, sell = (D(str(quotes[d])) for d in (row["day"], dates[0], dates[4]))
    actual = next(r["actual_pct"][4] for r in window["outcomes"] if r["symbol"] == symbol)
    if abs((sell / start - 1) * 100 - D(str(actual))) > D(".000005"):
        raise ValueError("五日结算与收盘价不符")
    shares = 200 if symbol.startswith("688") else 100
    cost, proceeds = buy * shares, sell * shares
    paid = cost + _fee(cost)
    profit = proceeds - _fee(proceeds) - paid
    return dict(row, actual=actual, start=float(start), entry=dates[0], exit=dates[4],
                buy=float(buy), sell=float(sell), shares=shares, buy_fee=float(_fee(cost)),
                sell_fee=float(_fee(proceeds)), paid=float(paid), profit=float(profit),
                net_pct=float(100 * profit / paid))


def dossier(data: Path, ceiling: str, *, reveal: bool = False) -> dict:
    # The identity of the example itself was chosen after observing outcomes.
    if ceiling < "2026-11-12":
        raise KeyError("尚未到达完整案例的归档日")
    forecast = _archive(data, "forecast")
    snapshots = forecast["dates"]
    days = sorted(d for d in snapshots if "2026-01-05" <= d <= "2026-11-04")
    candidates = []
    for day in days:
        pool = snapshots[day]["predictions"]
        top = pool[0]
        if top["rank"] != 1 or top["name"] not in NAMES or top["forecast_pct"][4] <= 0:
            continue
        base = top["price_volume_forecast_pct"][4]
        candidates.append(dict(day=day, symbol=top["symbol"], name=top["name"], size=len(pool),
                               graph=top["forecast_pct"][4], price=base,
                               price_rank=1 + sum(r["price_volume_forecast_pct"][4] > base for r in pool)))
    card = next(row for row in candidates if row["day"] == CASE)
    result = dict(card=card, build=forecast["build_id"], names=NAMES, sessions=len(days))
    if not reveal:
        return result
    history = _archive(data, "history")
    outcomes = _archive(data, "outcomes")["dates"]
    rows = [_trade(r, history["series"], outcomes[r["day"]]) for r in candidates]
    hits = [r for r in rows if r["actual"] > 0 and r["profit"] > 0]
    if not hits or hits[0]["day"] != CASE:
        raise ValueError("归档与选例规则不符")
    return dict(result, card=hits[0], rows=rows, hits=len(hits), losses=sum(r["profit"] < 0 for r in rows),
                adjustment=history["adjustment"])
