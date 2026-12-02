"""Read model runs and their settlements as separate research views."""
from __future__ import annotations

import json
import math
from bisect import bisect_right
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

CHINA = ZoneInfo("Asia/Shanghai")
FORECAST_SCHEMA = "fingraph-forecast-v1"
OUTCOME_SCHEMA = "fingraph-forecast-outcomes-v1"
CLOSE_COMPARISON_SESSIONS = 5


def _day(value: str) -> str:
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError("日期必须是 YYYY-MM-DD")


def _invalid_constant(value):
    raise ValueError(f"预测文件含有非有限数值 {value}")


@lru_cache(maxsize=18)
def _read_snapshot(path: Path, modified: int, size: int) -> dict:
    if size > 24_000_000:
        raise ValueError("预测文件超过大小限制")
    return json.loads(path.read_bytes(), parse_constant=_invalid_constant)


def _read(path: Path) -> dict:
    try:
        stat = path.stat()
        return _read_snapshot(path, stat.st_mtime_ns, stat.st_size)
    except FileNotFoundError:
        return {}


def _series(values, length: int) -> list | None:
    if not isinstance(values, list) or len(values) != length:
        return None
    if not all(v is None or (type(v) in (int, float) and math.isfinite(v)) for v in values):
        raise ValueError("曲线包含无效数据")
    return values


def _positive_close(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


class ForecastReplay:
    """The forecast response contains only data visible on the requested day.

    A historical run is reconstructed research. The current adjusted capture
    and fixed stock pool are recorded separately from its signal date.
    """

    def __init__(self, data_dir: Path, ceiling: str | None = None):
        self.data_dir = data_dir
        self.folder = data_dir / "final_forecast"
        today = datetime.now(CHINA).date().isoformat()
        self.ceiling = min(today, _day(ceiling)) if ceiling else today
        self.forecast = _read(self.folder / "forecast.json")
        if self.forecast and self.forecast.get("schema_version") != FORECAST_SCHEMA:
            raise ValueError("预测文件版本不受支持")

    def _companion(self, filename: str, schema: str) -> dict:
        result = _read(self.folder / filename)
        if not result:
            return {}
        if result.get("schema_version") != schema or any(
            result.get(key) != self.forecast.get(key) for key in ("build_id", "market_as_of", "horizon")
        ):
            raise ValueError("预测与行情文件版本不同，请刷新后重试")
        return result

    def dates(self) -> dict:
        dates = sorted(d for d in self.forecast.get("dates", {}) if _day(d) <= self.ceiling)
        return {"dates": dates, "latest": dates[-1] if dates else None,
                "market_as_of": self.forecast.get("market_as_of"), "horizon": self.forecast.get("horizon", 5)}

    def comparison_dates(self) -> list[str]:
        """Trading dates with both endpoints in the archived five-session window."""
        history = self._companion("history.json", FORECAST_SCHEMA)
        calendar = history.get("calendar", [])
        ceiling = min(self.ceiling, self.forecast.get("market_as_of") or "")
        return calendar[CLOSE_COMPARISON_SESSIONS:bisect_right(calendar, ceiling)]

    def closing_prices(self, as_of: str, symbols: list[str], sessions: int = CLOSE_COMPARISON_SESSIONS) -> dict:
        """Find both endpoints in the shared exchange calendar without shifting missing closes."""
        cutoff = _day(as_of)
        if cutoff > self.ceiling:
            raise ValueError("研究日期超过当前可用的查询时点")
        if cutoff > self.forecast.get("market_as_of", ""):
            raise ValueError("研究日期超过归档行情范围")
        if type(sessions) is not int or not 1 <= sessions <= 252:
            raise ValueError("交易日间隔须在 1 至 252 之间")
        history = self._companion("history.json", FORECAST_SCHEMA)
        calendar = history.get("calendar", [])
        end = bisect_right(calendar, cutoff) - 1
        if end < sessions:
            raise ValueError("该日期之前的行情不足")
        first, last = calendar[end - sessions], calendar[end]
        closes = {}
        for symbol in symbols:
            by_date = dict(history.get("series", {}).get(symbol, []))
            prices = [by_date.get(day) for day in (first, last)]
            closes[symbol] = prices if all(map(_positive_close, prices)) else None
        return {"start_date": first, "end_date": last, "sessions": sessions, "closes": closes}

    def market_context(self, as_of: str, symbols: list[str], lookback: int = 20) -> dict:
        """Return recent closes on one calendar, retaining missing sessions as gaps."""
        if type(lookback) is not int or not 5 <= lookback <= 60:
            raise ValueError("回看交易日数须在 5 至 60 之间")
        history = self._companion("history.json", FORECAST_SCHEMA)
        calendar = history.get("calendar", [])
        cutoff = min(self.ceiling, self.forecast.get("market_as_of") or self.ceiling) if as_of == "latest" else _day(as_of)
        if cutoff > self.ceiling:
            raise ValueError("研究日期超过当前可用的查询时点")
        end = bisect_right(calendar, cutoff)
        if end == 0:
            raise KeyError("研究日及之前没有归档行情")
        dates = calendar[max(0, end - lookback - 1):end]
        stocks = []
        for symbol in symbols:
            prices = dict(history.get("series", {}).get(symbol, []))
            closes = [prices.get(day) for day in dates]
            closes = [close if _positive_close(close) else None for close in closes]
            row = {"symbol": symbol, "close": closes}
            for span in (5, 20):
                first = closes[-1 - span] if len(closes) > span else None
                last = closes[-1]
                row[f"return_{span}d_pct"] = round((last / first - 1) * 100, 6) if first and last else None
            stocks.append(row)
        return {"as_of": cutoff, "price_as_of": dates[-1], "dates": dates,
                "adjustment": history.get("adjustment"), "stocks": stocks}

    def _snapshot(self, as_of: str) -> tuple[str, dict]:
        if as_of == "latest":
            as_of = self.dates()["latest"]
            if as_of is None:
                raise KeyError("暂无可用预测")
        as_of = _day(as_of)
        item = self.forecast.get("dates", {}).get(as_of)
        if as_of > self.ceiling or item is None:
            raise KeyError(f"{as_of} 没有可用的预测记录")
        return as_of, item

    def predict(self, as_of: str = "latest", *, limit: int = 38, graph_symbol: str | None = None,
                symbols: list[str] | None = None, include_context: bool = True) -> dict:
        as_of, snapshot = self._snapshot(as_of)
        horizon = self.forecast["horizon"]
        universe = snapshot["predictions"]
        candidates = universe if symbols is None else [item for item in universe if item["symbol"] in symbols]
        rows = []
        for item in candidates[:limit]:
            row = {key: item[key] for key in ("symbol", "name", "score", "rank") if key in item}
            curve = _series(item.get("forecast_pct"), horizon)
            if curve is not None:
                row["forecast_pct"] = curve
            baseline = _series(item.get("price_volume_forecast_pct"), horizon)
            if baseline is not None:
                row["price_volume_forecast_pct"] = baseline
            for key in ("peer_count", "peer_examples", "peer_return_5d_pct", "peer_return_20d_pct"):
                if key in item:
                    row[key] = item[key]
            rows.append(row)
        result = {"as_of": as_of, "market_as_of": self.forecast["market_as_of"],
                  "horizon": horizon, "model": self.forecast["model"],
                  "basis": "as_of_close", "score_type": self.forecast.get("score_type"),
                  "model_kind": "reconstructed", "outcome_available": bool(snapshot.get("settled")),
                  "universe_size": len(universe), "predictions": rows}
        if symbols is not None:
            covered = {item["symbol"] for item in candidates}
            result["requested_symbols"] = symbols
            result["without_forecast"] = [symbol for symbol in symbols if symbol not in covered]
        if not include_context:
            return result
        history = self._companion("history.json", FORECAST_SCHEMA).get("series", {})
        result["history"] = []
        for row in rows:
            visible = [(day, close) for day, close in history.get(row["symbol"], []) if _day(day) <= as_of][-20:]
            result["history"].append({"symbol": row["symbol"], "dates": [day for day, _ in visible],
                                      "close": [close for _, close in visible]})
        if graph_symbol and not any(row["symbol"] == graph_symbol for row in rows):
            raise KeyError("该证券不在本次预测名单中")
        selected = [row for row in rows if row["symbol"] == graph_symbol] if graph_symbol else rows[:3]
        evidence_symbols = list(dict.fromkeys(s for row in selected for s in [row["symbol"], *row.get("peer_examples", [])]))[:12]
        result["graph"] = self._graph(as_of, evidence_symbols)
        return result

    def _graph(self, as_of: str, symbols: list[str]) -> dict:
        graph_path = self.data_dir / "final_graph" / "graph.json"
        if not symbols:
            return {"nodes": [], "edges": [], "sources": []}
        if graph_path.is_file():
            from final_graph import load_business_graph
            return load_business_graph(graph_path, as_of, symbols)
        from stock_research import StockResearch
        return StockResearch(self.data_dir, as_of).business_graph(symbols=symbols, historical=True)

    def reveal(self, as_of: str) -> dict:
        as_of, snapshot = self._snapshot(as_of)
        settled = self._companion("outcomes.json", OUTCOME_SCHEMA).get("dates", {}).get(as_of)
        if not snapshot.get("settled") or not settled:
            raise KeyError(f"{as_of} 之后的五个交易日尚未完整结算")
        days = [_day(day) for day in settled["future_dates"]]
        horizon = self.forecast["horizon"]
        if len(days) != horizon or days != sorted(set(days)) or days[0] <= as_of:
            raise ValueError("结算行情日期与预测窗口不一致")
        if days[-1] > self.ceiling:
            raise KeyError(f"{as_of} 之后的五个交易日尚未完整结算")
        predictions = {row["symbol"] for row in snapshot["predictions"]}
        outcomes = []
        for item in settled["outcomes"]:
            curve = _series(item.get("actual_pct"), horizon)
            if curve is not None and item["symbol"] in predictions:
                outcomes.append({"symbol": item["symbol"], "actual_pct": curve})
        return {"as_of": as_of, "basis": "as_of_close", "dates": days, "outcomes": outcomes}

    def evaluation(self) -> dict:
        return {"build_id": self.forecast.get("build_id"), "model": self.forecast.get("model"),
                "evaluation": self.forecast.get("evaluation", {})}
