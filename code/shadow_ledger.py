"""Post-protocol diagnostic. Five independent paper accounts per strategy, no tuning."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from statistics import mean

from audit_signal_stress import require
from forward_receipt import digest
from shadow_model import DATA, END, FOLDER, TRIAL, predict
from shadow_trial import NAMES, POLICY, _fixed_inputs, allocation, metrics, read

CAPITAL = POLICY["capital_cny"] * 100  # All accounting, including fees, in integer fen.
PATH = FOLDER / "public_ledger.json"


def lot(symbol, shares):
    if symbol.startswith("688"):
        return shares if shares >= 200 else 0
    return max(0, shares // 100 * 100)


def charged(amount, slip):
    return max(500, (amount * 10 + 5000) // 10000) + (amount * slip + 5000) // 10000


def block(symbol, prior, now, flag, side):
    """Conservative close screen, not a reconstruction of an exchange order book."""
    require(prior > 0 and now > 0 and side in ("buy", "sell"), "invalid quote or side")
    if flag in ("one_price", "missing_or_no_volume", "gap_before_quote"):
        return flag
    band = 20 if symbol.startswith(("300", "301", "688")) else 10
    upper, lower = [(prior * (100 + sign * band) + 50) // 100 for sign in (1, -1)]
    if now > upper or now < lower:
        return "outside_standard_band"
    if side == "buy" and now == upper:
        return "upper_close"
    if side == "sell" and now == lower:
        return "lower_close"
    return None


def account(days, prices, issues, targets, offset, slip=0, details=False):
    """Signal-day lots; delayed sales retried daily. No simultaneous replacement of a blocked book."""
    starts = list(range(offset, len(days) - 5, 5))
    cash = peak = CAPITAL
    drawdown = costs = turnover = buys = sells = 0
    due = None
    units, rejected, fills, curve = {}, [], [], []
    for i, day in enumerate(days):
        opening_blocked = bool(units)
        mark = prices[day]

        def trade(symbol, number, side):
            nonlocal cash, costs, turnover, buys, sells
            px = mark[symbol]
            reason = block(symbol, prices[days[i-1]][symbol], px, issues.get(day, {}).get(symbol), side)
            amount = px * number
            cost = charged(amount, slip)
            if side == "buy":
                if not number:
                    reason = "below_lot"
                elif amount + cost > cash:
                    reason = reason or "cash_short"
            if reason:
                rejected.append([day, symbol, side, reason])
                return
            if side == "buy":
                units[symbol] = number
                cash -= amount + cost
                buys += 1
            else:
                del units[symbol]
                cash += amount - cost
                sells += 1
            costs += cost
            turnover += amount
            if details:
                fills.append([day, symbol, side, number, px, cost])

        if units and i >= due:
            for symbol in sorted(units):
                trade(symbol, units[symbol], "sell")
        if i - 1 in starts:
            if opening_blocked:
                rejected.append([day, "*", "buy", "previous_book_pending"])
            else:
                # Quantity decided at T close. A gap may exhaust the account; no borrowing.
                capital, due = cash, i + 4
                for symbol, w in sorted(targets[days[i-1]].items()):
                    shares = lot(symbol, int(capital * w / prices[days[i-1]][symbol]))
                    trade(symbol, shares, "buy")
        nav = cash + sum(n * mark[s] for s, n in units.items())
        require(cash >= 0 and nav > 0, "account overdrawn")
        peak = max(nav, peak)
        drawdown = max(drawdown, (peak - nav) / peak)
        curve.append(round(nav / 100, 2))
    rec = {"signals": [days[i] for i in starts], "net_nav_pct": round((nav / CAPITAL - 1) * 100, 6),
           "max_drawdown_pct": round(100 * drawdown, 6), "end_cash_cny": cash / 100,
           "cost_cny": costs / 100, "traded_cny": turnover / 100, "buy_fills": buys, "sell_fills": sells,
           "not_liquidated": units, "nav_cny": curve, "blocked": rejected}
    if details:
        rec["fills_fen"] = fills
    return rec


def attribution(cards, days, prices):
    """Compare all rolling windows, including when a single broad move spans several labels."""
    coverage, ret, times = [], [], Counter()
    for i, card in enumerate(cards[:-5]):
        rows = card["rows"]
        tickers = [r["symbol"] for r in rows]
        scores = {m: [r["forecast_fraction"][m][-1] for r in rows] for m in NAMES[:2]}
        realised = [prices[days[i+5]][s] / prices[days[i]][s] - 1 for s in tickers]
        sets = [set(allocation(rows, m)) for m in NAMES[:2]]
        coverage.append(sum(bool(r["peers"]) for r in rows))
        times.update(days[i+2:i+6])
        ret.append({"signal": card["as_of"], "shared_top_names": len(sets[0] & sets[1]),
                    "n": len(rows), "with_peers": coverage[-1],
                    "avg_graph_minus_price_abs_pp": round(100 * mean(abs(x - y) for x, y in zip(*scores.values())), 6),
                    "realised_mean_pct": round(100 * mean(realised), 6),
                    "predicted_mean_pct": round(100 * mean(scores["with_graph"]), 6),
                    "ic": {k: metrics(x, realised)["rank_ic"] for k, x in scores.items()}})
    matched = set.intersection(*[{r["symbol"] for r in c["rows"]} for c in cards[:-5]])
    moves = {b: round(100 * mean(prices[b][s] / prices[a][s] - 1 for s in sorted(matched)), 6)
             for a, b in zip(days, days[1:])}
    return {"matched": len(matched), "daily_equal_move_pct": moves, "windows_holding_each_move": dict(times),
            "windows": ret, "mean_ic": {k: round(mean(r["ic"][k] for r in ret), 6) for k in NAMES[:2]},
            "shared_names": sum(r["shared_top_names"] for r in ret),
            "rows_with_peer": sum(coverage), "rows": sum(r["n"] for r in ret)}


def run(details=False):
    model, history, graph = _fixed_inputs(END, DATA)
    dates = history["calendar"]
    start = dates.index(TRIAL)
    days = dates[start:]
    cards = [predict(model, history, graph, dates, i) for i in range(start, len(dates))]
    prices = {d: {} for d in days}
    for symbol, series in history["series"].items():
        for d, close in series:
            if d in prices:
                prices[d][symbol] = round(close * 100)
    result = {"kind": "retrospective_post_protocol_diagnostic", "dates": days,
              "model_digest": digest(model), "card_digests": [digest(c) for c in cards],
              "slippage_bps": [0, 10], "base_bps": 10, "capital_cny": CAPITAL // 100,
              "attribution": attribution(cards, days, prices), "paths": {}}
    for m in NAMES:
        targets = {card["as_of"]: allocation(card["rows"], m) for card in cards[:-5]}
        paths = []
        for offset in range(5):
            base = account(days, prices, history["issues"], targets, offset, details=details)
            stress = account(days, prices, history["issues"], targets, offset, 10, details=details)
            base["stress_net_nav_pct"] = stress["net_nav_pct"]
            if details:
                base["stress"] = stress
            paths.append(base)
        result["paths"][m] = paths
    return result


PUBLIC_DIGEST = "f1e75531ff18780252fa02e13a2d67523320ddf5521b26bff2e09a961481d205"


def sanitize(result):
    """Only summary counts and aggregate NAV. Keep individual order details private."""
    moves = result["attribution"]["daily_equal_move_pct"]
    high = sorted(moves, key=lambda d: (-moves[d], d))[:2]
    result["largest_pool_rises"] = high
    for paths in result["paths"].values():
        for path in paths:
            nav = path["nav_cny"]
            # The original realised path is unchanged. Attribute two increments in
            # initial-capital units; do NOT call this a simulated alternate strategy.
            gain = sum(nav[i] - nav[i-1] for i, d in enumerate(result["dates"]) if d in high)
            path["largest_pool_days_contribution_pp"] = round(100 * gain / POLICY["capital_cny"], 6)
            path["other_days_contribution_pp"] = round(path["net_nav_pct"]
                                                       - path["largest_pool_days_contribution_pp"], 6)
            path["blocked_counts"] = dict(Counter(item[-1] for item in path.pop("blocked")))
            path["unliquidated_count"] = len(path.pop("not_liquidated"))
            path.pop("fills_fen", None)
            path.pop("stress", None)
    return result


def load_report(as_of=END, data_dir=DATA):
    """A full-window diagnostic, never available for a prior research date."""
    require(as_of == END, "full diagnostic requires the end of the study")
    report = read(data_dir / "shadow_trial" / PATH.name)
    require(digest(report) == PUBLIC_DIGEST, "diagnostic archive mismatch")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--recompute", action="store_true", help="verify against locally installed inputs")
    choice.add_argument("--details", action="store_true", help="local only: fills in fen, including stress paths")
    args = parser.parse_args()
    if args.details:
        print(json.dumps(run(True), ensure_ascii=False, allow_nan=False))
    else:
        archived = load_report()
        if args.recompute:
            require(sanitize(run()) == archived, "accounting mismatch")
        for m, paths in archived["paths"].items():
            print(m, [p["net_nav_pct"] for p in paths])
