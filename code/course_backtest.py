"""Read like-for-like historical backtest evidence from the course archive."""
from __future__ import annotations

import json
from math import isfinite
from pathlib import Path

ARCHIVE = "filing_forecast_experiment.json"
STRATEGIES = {
    "with_graph": "量价 + 细分同业图谱",
    "price_volume": "仅量价",
    "equal_weight": "同池等权",
}


def course_backtest(data_dir: Path) -> dict:
    path = data_dir / "final_forecast" / ARCHIVE
    if not path.is_file():
        raise FileNotFoundError(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    windows = []
    for year, window in sorted(data["windows"].items()):
        trading = window["trading"]
        rows = []
        for key, label in STRATEGIES.items():
            row = trading["summary"][key]
            values = {field: float(row[field]) for field in ("net_return_pct", "max_drawdown_pct")}
            if not all(isfinite(value) for value in values.values()):
                raise ValueError("回测归档指标无效。")
            rows.append({"id": key, "label": label, **values})
        windows.append({
            "year": year,
            "start": trading["start"],
            "end": trading["end"],
            "terms": {field: trading[field] for field in (
                "top_k", "decision_every_sessions", "cost_rate_per_side", "min_cost_cny", "execution"
            )},
            "rows": rows,
            "graph_minus_price_volume_pp": rows[0]["net_return_pct"] - rows[1]["net_return_pct"],
        })
    return {"kind": "archived_simulation", "archive": f"data/final_forecast/{ARCHIVE}", "windows": windows}
