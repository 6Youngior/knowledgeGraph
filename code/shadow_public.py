"""Read the derived historical study; optional exact local recomputation with verified exchange inputs."""
from __future__ import annotations

import argparse
from pathlib import Path

from audit_signal_stress import require
from forward_receipt import digest, save_new
from shadow_inputs import sessions
from shadow_model import DATA, END, FOLDER, TRIAL, fit_model, predict, read_archive
import shadow_trial as trial

SIGNALS = "6ff609f1ba1196bfa66b6ef439fde9d3b2a6a2d12ddc9459bb07a86022061d7d"
RESULT = "f83f65ff8a9a2f987a0e29460044de79e49e6c9e4ce5937512572b4888602f03"


def checked(folder, filename, sha):
    doc = trial.read(folder / filename)
    require(digest(doc) == sha, f"unexpected derived archive: {filename}")
    return doc


def public_windows(windows):
    """Allow only portfolio-level, not per-security, realized metrics."""
    out = []
    for r in windows:
        row = {k: r[k] for k in ("as_of", "card_digest", "status", "missing_at_signal",
                                 "sessions_observed", "entry", "exit", "holding_intervals",
                                 "coverage", "metrics") if k in r}
        if "trading" in r:
            row["trading"] = {m: {k: v[k] for k in ("net_return_pct", "stress_return_pct", "execution_checks")}
                              for m, v in r["trading"].items()}
        out.append(row)
    return out


def derive(snapshot):
    """Recreate the two distributable objects locally, without writing quotes to the repository."""
    trial.check_basis(snapshot)
    graph, archive = read_archive()
    study = trial.study(snapshot, digest(snapshot))
    require(study["model"] == trial.read(FOLDER / "frozen_model.json"), "coefficient mismatch")
    cards = []
    for d in snapshot["calendar"]:
        history = trial.validate(snapshot, digest(snapshot), archive, d)
        dates = history["calendar"]
        card = predict(study["model"], history, graph, dates, len(dates)-1)
        cards.append({**card, "kind": trial.KIND, "source_basis": history["adjustment"],
                      "coverage": len(card["rows"]), "universe": len(graph.companies),
                      "market_flags": history["issues"].get(d, {})})
    signals = {"kind": trial.KIND, "quote_basis_digest": trial.BASIS, "cards": cards}
    result = {key: study[key] for key in ("kind", "isolated_overlap", "issues", "policy", "summary")}
    result.update(windows=public_windows(study["windows"]), signals_digest=digest(signals))
    return signals, result


def verify(snapshot):
    signals, result = derive(snapshot)
    require(digest(signals) == SIGNALS and digest(result) == RESULT, "derived study differs")
    return result["summary"]


def select(as_of, data_dir):
    folder = Path(data_dir) / "shadow_trial"
    require(as_of in tuple(sessions(TRIAL, END)), "not a study session")
    checked(folder, "frozen_model.json", trial.COEFFICIENTS)
    return folder, trial.local_path(data_dir).is_file()


def predict_day(as_of: str, data_dir=DATA):
    folder, local = select(as_of, data_dir)
    if local:
        card = trial.predict_day(as_of, data_dir)
    else:
        signals = checked(folder, "public_signals.json", SIGNALS)
        card = next(r for r in signals["cards"] if r["as_of"] == as_of)
    return {**card, "retrieval_mode": "local_recomputed" if local else "archived_derived"}


def settled_through(as_of: str, data_dir=DATA):
    folder, local = select(as_of, data_dir)
    if local:
        obj = trial.settled_through(as_of, data_dir)
        return {**obj, "windows": public_windows(obj["windows"]), "retrieval_mode": "local_recomputed"}
    obj = checked(folder, "public_result.json", RESULT)
    days = list(sessions(TRIAL, as_of))
    rows = []
    for i, original in enumerate(obj["windows"][:len(days)]):
        if i + 5 >= len(days):
            row = {k: original[k] for k in ("as_of", "card_digest", "missing_at_signal")}
            row.update(status="pending", sessions_observed=len(days)-1-i)
            rows.append(row)
        else:
            require(original["exit"] <= as_of, "future outcome")
            rows.append(original)
    return {"kind": trial.KIND, "as_of": as_of, "policy": obj["policy"], "summary": trial.summarise(rows),
            "windows": rows, "isolated_overlap": obj["isolated_overlap"],
            "issues": {d: v for d, v in obj["issues"].items() if d <= as_of},
            "retrieval_mode": "archived_derived"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, help="validate and locally install a packed snapshot")
    parser.add_argument("--as-of", default=END)
    args = parser.parse_args()
    if args.install:
        snapshot = trial.read(args.install)
        print(verify(snapshot))
        dest = trial.local_path(DATA)
        dest.parent.mkdir(parents=True, exist_ok=True)
        save_new(dest, snapshot)
    else:
        checked(FOLDER, "public_signals.json", SIGNALS)
        checked(FOLDER, "public_result.json", RESULT)
        require(digest(fit_model(read_archive()[1], read_archive()[0])) == trial.COEFFICIENTS, "refit differs")
        report = settled_through(args.as_of)
        print(report["retrieval_mode"], report["summary"])


if __name__ == "__main__":
    main()
