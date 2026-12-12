"""Fit, predict, and score FinGragh's independent, close-only historical extension."""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from statistics import correlation, mean

from audit_signal_stress import EXPOSURE, require, simulate, weights
from forward_receipt import SHANGHAI, digest, save_new
from shadow_inputs import pack, sessions, validate
from shadow_model import DATA, COLS, END, FOLDER, TRIAL, fit_model, predict, read_archive

KIND = "retrospective_exchange_close_shadow"
LIVE = "unverified_same_day_shadow"
NAMES = ("with_graph", "price_only", "equal_weight")
POLICY = {"top_k": 8, "tie": "split", "capital_cny": 1000000, "exposure": .95,
          "entry": 1, "exit": 5, "one_way_bps": 10, "extra_one_way_bps": 10, "min_fee_cny": 5}


def rank(values):
    return [1 + sum(x < v for x in values) + (values.count(v) - 1) / 2 for v in values]


def metrics(pred, actual):
    ic = None
    if len(set(pred)) > 1 and len(set(actual)) > 1:
        ic = round(correlation(rank(pred), rank(actual)), 6)
    return {"mae_pp": round(100 * mean(abs(a - p) for a, p in zip(actual, pred)), 6), "rank_ic": ic}


def allocation(rows, name):
    if name == "equal_weight":
        return {r["symbol"]: EXPOSURE / len(rows) for r in rows}
    return weights({r["symbol"]: r["forecast_fraction"][name][-1] for r in rows}, "split")


def evaluate(card, history, *, details=False):
    """Never prune at T using future availability. An incomplete window cannot be scored."""
    start = history["calendar"].index(card["as_of"])
    days = history["calendar"][start:start + 6]
    if len(days) < 6:
        return {"status": "pending", "sessions_observed": len(days) - 1}
    rows = card["rows"]
    if len(rows) < 8:
        return {"status": "insufficient_coverage"}
    prices = {r["symbol"]: dict(history["series"].get(r["symbol"], [])) for r in rows}
    if any(d not in p for p in prices.values() for d in days):
        return {"status": "missing_quote", "missing": {s: [d for d in days if d not in p]
                for s, p in prices.items() if any(d not in p for d in days)}}
    marks = {d: {s: p[d] for s, p in prices.items()} for d in days}
    actual = [p[days[-1]] / p[days[0]] - 1 for p in prices.values()]
    estimates = {m: metrics([r["forecast_fraction"][m][-1] for r in rows], actual) for m in COLS}
    estimates["flat"] = metrics([0.0] * len(rows), actual)
    trading = {}
    for name in NAMES:
        target = allocation(rows, name)
        flags = {d: {s: flag for s, flag in history["issues"].get(d, {}).items() if s in target}
                 for d in [days[1], days[-1]]}
        flags = {d: flags[d] for d in flags if flags[d]}
        policy = {days[0]: target}
        base = simulate(days, marks, policy, .001, keep=details)
        stress = simulate(days, marks, policy, .002)
        trading[name] = {"net_return_pct": base["net_return_pct"], "stress_return_pct": stress["net_return_pct"],
                         "execution_checks": flags}
        if details:
            trading[name].update({"target": target, "ledger": base})
    return {"status": "paper_only", "entry": days[1], "exit": days[-1], "holding_intervals": 4,
            "coverage": len(rows), "metrics": estimates, "trading": trading}


def summarise(windows):
    full = [r for r in windows if r["status"] == "paper_only"]
    summary = {"scored": len(full), "all_signals": len(windows),
               "pending": sum(r["status"] == "pending" for r in windows)}
    if full:
        for name in NAMES:
            rows = [r["trading"][name] for r in full]
            summary[name] = {
                "mean_independent_return_pct": round(mean(r["net_return_pct"] for r in rows), 6),
                "positive_windows": sum(r["net_return_pct"] > 0 for r in rows),
                "execution_review_windows": sum(bool(r["execution_checks"]) for r in rows),
            }
        summary["mean_mae_pp"] = {m: round(mean(r["metrics"][m]["mae_pp"] for r in full), 6)
                                 for m in (*COLS, "flat")}
        summary["graph_ahead_of_price"] = sum(r["trading"]["with_graph"]["net_return_pct"]
                                              > r["trading"]["price_only"]["net_return_pct"] for r in full)
    return summary


def study(snapshot, expected):
    graph, history = read_archive()
    require(snapshot["calendar"] == list(sessions(TRIAL, END)), "not the fixed study dates")
    model = fit_model(history, graph)
    cards, windows = [], []
    for day in snapshot["calendar"]:
        as_of = validate(snapshot, expected, history, day)
        dates = as_of["calendar"]
        card = predict(model, as_of, graph, dates, len(dates) - 1)
        cards.append(card)
    # Do not load any realised labels until every dated score has been generated.
    through_end = validate(snapshot, expected, history, END)
    for card in cards:
        day = card["as_of"]
        windows.append({"as_of": day, "card_digest": digest(card), "missing_at_signal": card["missing"],
                        **evaluate(card, through_end, details=day == TRIAL)})
    return {"kind": KIND, "model": model, "fixed_first_signal": cards[0],
            "latest_signal": cards[-1], "extension_digest": expected, "isolated_overlap": through_end["isolated"],
            "issues": through_end["issues"], "policy": POLICY, "summary": summarise(windows), "windows": windows}


def infer_unsettled(snapshot, expected, now):
    now = now.astimezone(SHANGHAI)
    today = now.date().isoformat()
    require(today > END and today == snapshot["calendar"][-1] and now.weekday() < 5 and now.hour >= 15,
            "must supply today's post-close data with no future sessions")
    graph, archive = read_archive()
    current = validate(snapshot, expected, archive, today)
    dates = current["calendar"]
    model = fit_model(archive, graph)
    card = predict(model, current, graph, dates, len(dates) - 1)
    for entry in snapshot["series"].values():
        captured = datetime.fromisoformat(entry["retrieved"]).astimezone(SHANGHAI)
        require(captured.date() == now.date() and captured.hour >= 15 and captured <= now,
                "need original after-close receipt before sealing")
    require(not card["missing"] and not current["excluded"], "incomplete today: do not issue a full-pool seal")
    return {"kind": LIVE, "created": now.isoformat(), "source_digest": expected,
            "policy": POLICY.copy(), "card": card}


def settle_live(seal, committed_digest, first, later, expected, now):
    require(digest(seal) == committed_digest and seal["policy"] == POLICY and seal["kind"] == LIVE,
            "wrong external seal")
    timestamp = datetime.fromisoformat(seal["created"])
    require(infer_unsettled(first, seal["source_digest"], timestamp) == seal, "sealed generation mismatch")
    require(later["calendar"][:len(first["calendar"])] == first["calendar"], "revised trading calendar")
    current = now.astimezone(SHANGHAI)
    end = later["calendar"][-1]
    require(end < current.date().isoformat() or (end == current.date().isoformat() and current.hour >= 15),
            "future settlement")
    _, archive = read_archive()
    history = validate(later, expected, archive, end)
    for s, r in first["series"].items():
        new = later["series"].get(s, {})
        require(new.get("bars", [])[:len(r["bars"])] == r["bars"], "prior quotes changed")
        require({d: flag for d, flag in new.get("flags", {}).items() if d <= seal["card"]["as_of"]} == r["flags"],
                "prior warnings changed")
    return {"kind": LIVE, "receipt": committed_digest, "settlement_digest": expected,
            "result": evaluate(seal["card"], history, details=True)}


def read(path):
    return json.loads(path.read_bytes())


BASIS = "3ea0a815450eb5c32011b6d1849d25fe28b336dd0537e240d09c6a43ad867594"
COEFFICIENTS = "13e0d38364bc8f10247b573ce11649c7c6419bb26a9400703446747e9fba5a2d"


def local_path(data_dir=DATA):
    return Path(data_dir).parent / ".fingraph" / "shadow_trial" / "exchange_closes.json"


def check_basis(snapshot):
    # A recapture may have different retrieval times and raw response bytes.
    # The dated closes and warning flags must match the fixed experiment exactly.
    basis = {**snapshot, "series": {s: {"bars": e["bars"], "flags": e["flags"]}
                                   for s, e in snapshot["series"].items()}}
    require(digest(basis) == BASIS, "unexpected historical close/flag basis")


def _fixed_inputs(as_of: str, data_dir):
    """Compute from a fixed model and as-of inputs. Does not open the outcome report."""
    graph, history = read_archive(Path(data_dir))
    folder = Path(data_dir) / "shadow_trial"
    model = read(folder / "frozen_model.json")
    require(digest(model) == COEFFICIENTS, "unexpected frozen coefficients")
    snapshot = read(local_path(data_dir))
    check_basis(snapshot)
    current = validate(snapshot, digest(snapshot), history, as_of)
    return model, current, graph


def predict_day(as_of: str, data_dir=DATA):
    """Daily prediction from verified inputs, never the saved evaluation."""
    model, current, graph = _fixed_inputs(as_of, data_dir)
    days = current["calendar"]
    card = predict(model, current, graph, days, len(days) - 1)
    return {**card, "kind": KIND, "source_basis": current["adjustment"],
            "coverage": len(card["rows"]), "universe": len(graph.companies),
            "market_flags": current["issues"].get(as_of, {})}


def settled_through(as_of: str, data_dir=DATA):
    """Historical study, recomputed with all closes strictly truncated at as_of."""
    model, current, graph = _fixed_inputs(as_of, data_dir)
    days = current["calendar"]
    windows = []
    for i in range(days.index(TRIAL), len(days)):
        card = predict(model, current, graph, days, i)
        windows.append({"as_of": days[i], "card_digest": digest(card),
                        "missing_at_signal": card["missing"],
                        **evaluate(card, current, details=days[i] == TRIAL)})
    return {"kind": KIND, "as_of": as_of, "policy": dict(POLICY), "summary": summarise(windows),
            "windows": windows, "isolated_overlap": current["isolated"], "issues": current["issues"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="cmd", required=True)
    one = command.add_parser("predict")
    one.add_argument("--as-of", required=True)
    for name in ("replay", "pack", "seal", "settle"):
        sub = command.add_parser(name)
        if name == "replay":
            continue
        sub.add_argument("--out", type=Path, required=True)
        if name == "pack":
            sub.add_argument("--raw", type=Path, required=True)
            sub.add_argument("--calendar", type=Path, help="JSON array of all extension session dates")
            continue
        sub.add_argument("--snapshot", type=Path, required=True)
        sub.add_argument("--sha256", required=True)
        if name == "settle":
            sub.add_argument("--seal", type=Path, required=True)
            sub.add_argument("--commitment", required=True)
            sub.add_argument("--original", type=Path, required=True)
    args = parser.parse_args()
    now = datetime.now(SHANGHAI)
    if args.cmd == "predict":
        print(json.dumps(predict_day(args.as_of), ensure_ascii=False, indent=2))
        return
    if args.cmd == "replay":
        from shadow_public import verify
        print(verify(read(local_path())))
        return
    if args.cmd == "pack":
        days = read(args.calendar) if args.calendar else list(sessions(TRIAL, END))
        doc = pack(args.raw, days, read_archive()[1])
    elif args.cmd == "seal":
        doc = infer_unsettled(read(args.snapshot), args.sha256, now)
    else:
        doc = settle_live(read(args.seal), args.commitment, read(args.original), read(args.snapshot),
                          args.sha256, now)
    save_new(args.out, doc)
    print("Canonical SHA-256:", digest(doc))


if __name__ == "__main__":
    main()
