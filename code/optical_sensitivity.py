"""Offline sensitivity audit. CLI defaults to pre-event designs, never outcomes."""
import argparse
from bisect import bisect_right
import json
from math import fsum
from statistics import fmean

import optical_event_graph as graph
from optical_event_quant import HISTORY, HOLD, PEERS, SIDE_BPS, _closes, select


def _interpolate(x, peers):
    """Closest bracketing values only; split ties; never extrapolate."""
    lo = max((v for v in peers.values() if v <= x), default=None)
    hi = min((v for v in peers.values() if v >= x), default=None)
    if lo is None or hi is None:
        return {}
    masses = {lo: 1.0} if hi == lo else {lo: (hi-x)/(hi-lo), hi: (x-lo)/(hi-lo)}
    return {p: masses[v] / list(peers.values()).count(v)
            for p, v in peers.items() if v in masses}


def design(event, companies, history):
    sel = select(event, companies, history)
    modules = {p["symbol"]: p["momentum_pct"] for p in sel["pairs"]}
    nearest = {p["symbol"]: {p["peer"]: 1.0} for p in sel["pairs"]}
    # select() normally omits peers with zero matches. Restrict one peer at
    # a time to reuse its exact evidence, completeness and calendar checks.
    candidates = [c for c in companies if c["role"] in PEERS]
    group = [c for c in companies if c["role"] == "module"]
    peers = {}
    for c in sorted(candidates, key=lambda c: c["symbol"]):
        pairs = select(event, group + [c], history)["pairs"]
        if pairs:
            peers[c["symbol"]] = pairs[0]["peer_momentum_pct"]

    supported = {}
    for s, x in modules.items():
        weights = _interpolate(x, peers)
        if weights:
            supported[s] = weights

    def summarize(weights):
        if not weights:
            return None
        gaps = [modules[s] - fsum(peers[p]*w for p, w in ws.items())
                for s, ws in weights.items()]
        basket = {p: fmean(ws.get(p, 0) for ws in weights.values()) for p in peers}
        return dict(by_module=weights, peer_weights=basket, mean_pre_gap_pp=fmean(gaps),
                    mean_abs_pre_gap_pp=fmean(map(abs, gaps)),
                    max_abs_pre_gap_pp=max(map(abs, gaps)))

    designs = {
        "nearest": summarize(nearest),
        "equal": summarize({s: {p: 1 / len(peers) for p in peers} for s in modules}),
        **{"only:" + p: summarize({s: {p: 1.0} for s in modules}) for p in peers},
        "supported_nearest": summarize({s: nearest[s] for s in supported}),
        "supported_blend": summarize(supported),
    }
    return dict(event_id=sel["event_id"], event_date=sel["event_date"],
                prior_session=sel["prior_session"], counts=sel["counts"],
                module_momentum_pct=modules, peer_momentum_pct=peers,
                supported=list(supported), designs=designs)


def reveal(plan, history):
    """Require a common complete panel for every full-sample comparison."""
    if not plan["designs"]["nearest"]:
        return dict(status="unmatched")
    days = history["calendar"]
    start = bisect_right(days, plan["event_date"])
    window = days[start:start + HOLD + 1]
    if len(window) != HOLD + 1:
        return dict(status="insufficient_window")
    symbols = [*plan["module_momentum_pct"], *plan["peer_momentum_pct"]]
    returns = {s: _closes(history, s, window) for s in symbols}
    if None in returns.values():
        return dict(status="missing_quotes", missing=[s for s in symbols if returns[s] is None])
    cost = SIDE_BPS / 10000
    # The same two-sided fee scales the gross difference; constants cancel.
    gaps = {}
    for name, spec in plan["designs"].items():
        if not spec:
            gaps[name] = None
            continue
        a = fmean(returns[s] for s in spec["by_module"])
        b = fsum(w * returns[p] for p, w in spec["peer_weights"].items())
        gaps[name] = 100 * (a - b) * (1-cost) / (1+cost)
    return dict(status="complete", entry_date=window[0], exit_date=window[-1],
                side_bps=SIDE_BPS, net_gap_pp=gaps)


def audit(show=False):
    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    plans = []
    for e in graph.events():
        packet = graph.optical_event(e["event_id"], e["event_date"])
        plans.append(design(packet["event"], packet["companies"], history))
    if show:
        for plan in plans:
            plan["replay"] = reveal(plan, history)
    return plans


def table(plans):
    """No outcome columns at all for an unrevealed plan."""
    names = ["nearest", "equal", *sorted({k for row in plans for k in row["designs"]
                                          if k.startswith("only:")}),
             "supported_nearest", "supported_blend"]
    show = all("replay" in row for row in plans)
    header = ["公告日", "区间内/匹配", "最近邻事前平均绝对差", "等权事前平均绝对差"]
    if show:
        header.extend(["窗口状态", *names])
    rows = [header, ["---"] * len(header)]
    for row in plans:
        cells = [row["event_date"], f'{len(row["supported"])}/{row["counts"]["matched"]}']
        for key in ("nearest", "equal"):
            spec = row["designs"][key]
            cells.append(f'{spec["mean_abs_pre_gap_pp"]:.2f}' if spec else "—")
        if show:
            cells.append(row["replay"]["status"])
            gaps = row["replay"].get("net_gap_pp", {})
            cells.extend("—" if gaps.get(k) is None else f"{gaps[k]:+.2f}" for k in names)
        rows.append(cells)
    print("单位：百分点。" + (" 状态列右侧为整件厂减对照的净收益差，仅作描述。" if show else ""))
    for cells in rows:
        print("| " + " | ".join(cells) + " |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reveal", action="store_true", help="include retrospective results")
    parser.add_argument("--table", action="store_true", help="compact Markdown instead of JSON")
    args = parser.parse_args()
    plans = audit(args.reveal)
    if args.table:
        table(plans)
    else:
        print(json.dumps(plans, indent=2, allow_nan=False))
