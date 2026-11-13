"""Read-only market analytics for the research desk.

The market package is a *current forward-adjusted (qfq) snapshot*.  It is useful
for a retrospective comparison of already-observed paths, but it is not a
point-in-time price history and must not be presented as a prediction source.

Only the Python standard library is used.  The root agent is expected to add
business-graph fields (products, evidence and overlap) around the values
returned here.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

__all__ = ["MarketAnalytics", "MarketAnalyticsError", "InvalidMarketData"]

_SOURCE_NOTE = (
    "使用当前前复权快照，按共同报价日对齐，计算初始权重买入持有的历史表现；未计交易费用。"
)
_SOURCE_MARKET = "current_qfq_snapshot_retrospective"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_REQUIRED_HEADER = ["symbol", "date", "close"]


class MarketAnalyticsError(ValueError):
    """Base error for invalid market data or arguments."""


class InvalidMarketData(MarketAnalyticsError):
    """The manifest, CSV, SHA, path or price rows are invalid."""


def _china_today() -> str:
    now = datetime.now(timezone(timedelta(hours=8)))
    return now.date().isoformat()


def _parse_date(value: Any, field: str = "date") -> date:
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        raise InvalidMarketData(f"{field} must be canonical YYYY-MM-DD: {value!r}")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise InvalidMarketData(f"invalid {field}: {value!r}") from exc
    if parsed.isoformat() != value:
        raise InvalidMarketData(f"{field} is not canonical: {value!r}")
    return parsed


def _finite_positive(value: Any, field: str = "close") -> float:
    if isinstance(value, bool):
        raise InvalidMarketData(f"{field} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidMarketData(f"{field} must be numeric: {value!r}") from exc
    if not math.isfinite(number) or number <= 0:
        raise InvalidMarketData(f"{field} must be finite and positive: {value!r}")
    return number


def _within(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def _sha_hex(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _SHA_RE.fullmatch(value):
        raise InvalidMarketData(f"{field} must be a 64-character SHA-256")
    return value.lower()


class MarketAnalytics:
    """Load one root-confined market snapshot and compute retrospective metrics.

    ``overview()`` returns a dict; ``stock_metrics()`` returns a list of rows;
    ``portfolio()`` returns the contract object.  Missing metric values are
    ``None``.  An unavailable snapshot (``as_of < available_at``) is exposed as
    an empty overview and a ``found: False`` portfolio result, never as leaked
    prices.
    """

    def __init__(self, directory: Path, as_of: str | None = None):
        self.directory = Path(directory).resolve()
        if not self.directory.is_dir():
            raise InvalidMarketData(f"market directory does not exist: {directory}")

        today = _china_today()
        if as_of is None:
            as_of = today
        if not isinstance(as_of, str):
            raise InvalidMarketData("as_of must be YYYY-MM-DD or null")
        as_of_date = _parse_date(as_of, "as_of")
        if as_of_date.isoformat() > today:
            raise InvalidMarketData("as_of cannot be later than today")
        self.as_of = as_of_date.isoformat()
        self._today = today

        manifest_path = (self.directory / "manifest.json").resolve()
        if not _within(self.directory, manifest_path) or not manifest_path.is_file():
            raise InvalidMarketData("manifest.json must be inside the market directory")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise InvalidMarketData("manifest.json is not valid UTF-8 JSON") from exc
        if not isinstance(manifest, dict):
            raise InvalidMarketData("manifest must be an object")
        if manifest.get("schema_version") != "research-market-v1":
            raise InvalidMarketData("unsupported manifest schema_version")

        available_at = _parse_date(manifest.get("available_at"), "available_at")
        self.available_at = available_at.isoformat()
        prices_file = manifest.get("prices_file")
        if not isinstance(prices_file, str) or not prices_file:
            raise InvalidMarketData("prices_file must be a non-empty relative path")
        relative = Path(prices_file)
        if relative.is_absolute():
            raise InvalidMarketData("prices_file must be relative")
        prices_path = (self.directory / relative).resolve()
        if not _within(self.directory, prices_path) or not prices_path.is_file():
            raise InvalidMarketData("prices_file escapes the market directory")
        expected_sha = _sha_hex(manifest.get("prices_sha256"), "prices_sha256")
        try:
            raw = prices_path.read_bytes()
            actual_sha = hashlib.sha256(raw).hexdigest()
            if actual_sha != expected_sha:
                raise InvalidMarketData("prices_sha256 does not match prices_file")
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InvalidMarketData("prices_file is not UTF-8") from exc
        except OSError as exc:
            raise InvalidMarketData("cannot read prices_file") from exc

        series = manifest.get("series")
        if not isinstance(series, list) or not series:
            raise InvalidMarketData("manifest.series must be a non-empty list")
        self.series: list[dict[str, Any]] = []
        by_symbol: dict[str, dict[str, Any]] = {}
        for item in series:
            if not isinstance(item, dict):
                raise InvalidMarketData("manifest series entry must be an object")
            symbol = item.get("symbol")
            if not isinstance(symbol, str) or not symbol:
                raise InvalidMarketData("series.symbol must be a non-empty string")
            if symbol in by_symbol:
                raise InvalidMarketData(f"duplicate manifest symbol: {symbol}")
            if item.get("adjustment") != "qfq":
                raise InvalidMarketData(f"unsupported adjustment for {symbol}")
            company = item.get("company")
            if not isinstance(company, str) or not company:
                raise InvalidMarketData(f"series.company missing for {symbol}")
            try:
                rows = int(item.get("rows"))
            except (TypeError, ValueError) as exc:
                raise InvalidMarketData(f"series.rows invalid for {symbol}") from exc
            if rows <= 0:
                raise InvalidMarketData(f"series.rows must be positive for {symbol}")
            start = _parse_date(item.get("data_start"), f"{symbol}.data_start")
            end = _parse_date(item.get("data_end"), f"{symbol}.data_end")
            if start > end:
                raise InvalidMarketData(f"series date range reversed for {symbol}")
            source_sha = item.get("source_sha256")
            if source_sha is None:
                raise InvalidMarketData(f"{symbol}.source_sha256 is required")
            _sha_hex(source_sha, f"{symbol}.source_sha256")
            normalized = {
                "symbol": symbol,
                "name": company,
                "data_start": start.isoformat(),
                "data_end": end.isoformat(),
                "rows": rows,
            }
            by_symbol[symbol] = normalized
            self.series.append(normalized)

        self._prices: dict[str, dict[str, float]] = {}
        seen: set[tuple[str, str]] = set()
        try:
            reader = csv.reader(text.splitlines())
            header = next(reader, None)
            if header != _REQUIRED_HEADER:
                raise InvalidMarketData("prices CSV header must be exactly symbol,date,close")
            for line_number, row in enumerate(reader, start=2):
                if not row:
                    continue
                if len(row) != 3:
                    raise InvalidMarketData(f"prices CSV line {line_number} must have 3 fields")
                symbol, raw_date, raw_close = row
                if symbol not in by_symbol:
                    raise InvalidMarketData(f"unknown CSV symbol: {symbol}")
                parsed_date = _parse_date(raw_date, f"prices line {line_number} date")
                close = _finite_positive(raw_close, f"prices line {line_number} close")
                key = (symbol, parsed_date.isoformat())
                if key in seen:
                    raise InvalidMarketData(f"duplicate symbol-date: {symbol} {parsed_date}")
                seen.add(key)
                self._prices.setdefault(symbol, {})[parsed_date.isoformat()] = close
        except csv.Error as exc:
            raise InvalidMarketData("prices CSV is malformed") from exc

        # Verify the manifest's row counts/ranges against the complete CSV, not
        # only the rows visible at as_of.
        for symbol, info in by_symbol.items():
            prices = self._prices.get(symbol, {})
            if len(prices) != info["rows"]:
                raise InvalidMarketData(
                    f"row count mismatch for {symbol}: manifest={info['rows']} csv={len(prices)}"
                )
            if not prices:
                raise InvalidMarketData(f"no price rows for {symbol}")
            dates = sorted(prices)
            if dates[0] != info["data_start"] or dates[-1] != info["data_end"]:
                raise InvalidMarketData(f"date range mismatch for {symbol}")

        self._available = self.as_of >= self.available_at
        self._visible: dict[str, list[tuple[str, float]]] = {}
        if self._available:
            for symbol in by_symbol:
                visible = [
                    (day, close)
                    for day, close in sorted(self._prices.get(symbol, {}).items())
                    if day <= self.as_of
                ]
                if visible:
                    self._visible[symbol] = visible
        self.market_as_of = (
            max(day for rows in self._visible.values() for day, _ in rows)
            if self._visible
            else None
        )
        self.calendar = sorted({day for rows in self._visible.values() for day, _ in rows})

    # ------------------------------------------------------------------
    # overview
    # ------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        if not self._available or not self._visible:
            return {
                "as_of": self.as_of,
                "found": False,
                "available_at": self.available_at,
                "market_as_of": None,
                "start": None,
                "end": None,
                "universe_size": 0,
                "coverage": [],
                "source_market": _SOURCE_MARKET,
                "note": _SOURCE_NOTE,
            }
        coverage = []
        for info in self.series:
            rows = self._visible.get(info["symbol"], [])
            if not rows:
                continue
            coverage.append({
                "symbol": info["symbol"],
                "name": info["name"],
                "data_start": info["data_start"],
                "data_end": info["data_end"],
                "rows": info["rows"],
                "visible_rows": len(rows),
                "visible_start": rows[0][0],
                "visible_end": rows[-1][0],
            })
        all_dates = [day for rows in self._visible.values() for day, _ in rows]
        return {
            "as_of": self.as_of,
            "found": bool(coverage),
            "available_at": self.available_at,
            "market_as_of": self.market_as_of,
            "start": min(all_dates) if all_dates else None,
            "end": max(all_dates) if all_dates else None,
            "universe_size": len(coverage),
            "coverage": coverage,
            "source_market": _SOURCE_MARKET,
            "note": _SOURCE_NOTE,
        }

    # ------------------------------------------------------------------
    # argument / metric helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _validate_lookback(lookback: Any) -> int:
        if isinstance(lookback, bool) or not isinstance(lookback, int):
            raise ValueError("lookback must be an integer between 20 and 252")
        if not 20 <= lookback <= 252:
            raise ValueError("lookback must be between 20 and 252")
        return lookback

    @staticmethod
    def _validate_symbol_list(symbols: Any, known: dict[str, dict[str, Any]]) -> list[str]:
        if isinstance(symbols, str) or not isinstance(symbols, (list, tuple)):
            raise ValueError("symbols must be a list of known tickers")
        result: list[str] = []
        seen: set[str] = set()
        for symbol in symbols:
            if not isinstance(symbol, str) or not symbol:
                raise ValueError("every symbol must be a non-empty string")
            if symbol not in known:
                raise ValueError(f"unknown symbol: {symbol}")
            if symbol in seen:
                raise ValueError(f"duplicate symbol: {symbol}")
            seen.add(symbol)
            result.append(symbol)
        return result

    @staticmethod
    def _validate_weights(weights: Any, count: int) -> list[float]:
        if weights is None:
            return [1.0 / count] * count
        if not isinstance(weights, (list, tuple)) or len(weights) != count:
            raise ValueError("weights must have one value per symbol")
        result: list[float] = []
        for weight in weights:
            if isinstance(weight, bool):
                raise ValueError("boolean weights are not allowed")
            try:
                value = float(weight)
            except (TypeError, ValueError) as exc:
                raise ValueError("weights must be finite numbers") from exc
            if not math.isfinite(value) or value < 0:
                raise ValueError("weights must be finite and non-negative")
            result.append(value)
        if abs(math.fsum(result) - 1.0) > 1e-8:
            raise ValueError("weights must sum to 1 within 1e-8")
        total = math.fsum(result)
        return [value / total for value in result]

    @staticmethod
    def _sample_volatility(returns: list[float]) -> float | None:
        if len(returns) < 2:
            return None
        return float(statistics.stdev(returns) * math.sqrt(252))

    @staticmethod
    def _max_drawdown(values: list[float]) -> float | None:
        if len(values) < 2:
            return None
        peak = values[0]
        worst = 0.0
        for value in values:
            peak = max(peak, value)
            worst = min(worst, value / peak - 1.0)
        return float(worst)

    @staticmethod
    def _daily_returns(closes: list[float]) -> list[float]:
        return [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]

    @staticmethod
    def _correlation(left: list[float], right: list[float]) -> float | None:
        if len(left) != len(right) or len(left) < 2:
            return None
        left_mean = math.fsum(left) / len(left)
        right_mean = math.fsum(right) / len(right)
        numerator = math.fsum(
            (x - left_mean) * (y - right_mean) for x, y in zip(left, right)
        )
        left_ss = math.fsum((x - left_mean) ** 2 for x in left)
        right_ss = math.fsum((y - right_mean) ** 2 for y in right)
        denominator = math.sqrt(left_ss * right_ss)
        if denominator == 0.0 or not math.isfinite(denominator):
            return None
        value = numerator / denominator
        if not math.isfinite(value):
            return None
        return float(max(-1.0, min(1.0, value)))

    # ------------------------------------------------------------------
    # stock metrics
    # ------------------------------------------------------------------
    def stock_metrics(self, symbols: Iterable[str] | None = None, lookback: int = 60) -> list[dict[str, Any]]:
        lookback = self._validate_lookback(lookback)
        known = {row["symbol"]: row for row in self.series}
        if symbols is None:
            selected = list(known)
        else:
            selected = self._validate_symbol_list(symbols, known)
        if not self._available:
            return []

        rows: list[dict[str, Any]] = []
        for symbol in selected:
            prices = self._visible.get(symbol, [])
            quotes = dict(prices)
            window_dates = self.calendar[-(lookback + 1):]
            missing = sum(day not in quotes for day in window_dates)
            full_window = len(window_dates) == lookback + 1 and missing == 0
            window = [quotes[day] for day in window_dates if day in quotes]
            returns = self._daily_returns(window) if full_window else []
            def period_return(sessions):
                if len(self.calendar) <= sessions:
                    return None
                end, start = self.calendar[-1], self.calendar[-sessions - 1]
                if end not in quotes or start not in quotes:
                    return None
                return quotes[end] / quotes[start] - 1.0
            return_20d = period_return(20)
            return_60d = period_return(60)
            volatility = self._sample_volatility(returns)
            max_drawdown = self._max_drawdown(window) if full_window else None
            rows.append({
                "symbol": symbol,
                "name": known[symbol]["name"],
                "return_20d": return_20d,
                "return_60d": return_60d,
                "volatility_annualized": volatility,
                "max_drawdown": max_drawdown,
                "observations": len(returns),
                "missing_sessions": missing,
                "start": window_dates[0] if window_dates else None,
                "end": window_dates[-1] if window_dates else None,
            })
        return rows

    # ------------------------------------------------------------------
    # portfolio
    # ------------------------------------------------------------------
    def _portfolio_holdings(self, symbols: list[str], weights: list[float]) -> list[dict[str, Any]]:
        names = {row["symbol"]: row["name"] for row in self.series}
        return [
            {"symbol": symbol, "name": names[symbol], "weight": weight}
            for symbol, weight in zip(symbols, weights)
        ]

    def portfolio(self, symbols: Iterable[str], weights: Iterable[float] | None = None, lookback: int = 60) -> dict[str, Any]:
        lookback = self._validate_lookback(lookback)
        known = {row["symbol"]: row for row in self.series}
        selected = self._validate_symbol_list(symbols, known)
        if not 2 <= len(selected) <= 20:
            raise ValueError("portfolio must contain between 2 and 20 unique symbols")
        weights_list = self._validate_weights(weights, len(selected))
        holdings = self._portfolio_holdings(selected, weights_list)
        base = {
            "as_of": self.as_of,
            "symbols": selected,
            "weights": weights_list,
            "lookback": lookback,
            "market_as_of": self.market_as_of,
            "available_at": self.available_at,
            "source_market": _SOURCE_MARKET,
            "note": _SOURCE_NOTE,
        }
        if not self._available:
            return {
                **base,
                "found": False,
                "reason": "snapshot_not_available",
                "start": None, "end": None, "observations": 0,
                "metrics": {
                    "cumulative_return": None,
                    "annualized_volatility": None,
                    "max_drawdown": None,
                },
                "correlations": [],
                "curve": [],
                "holdings": holdings,
            }

        active = [symbol for symbol, weight in zip(selected, weights_list) if weight > 0]
        common_sets = [set(day for day, _ in self._visible.get(symbol, [])) for symbol in active]
        common = sorted(set.intersection(*common_sets)) if common_sets else []
        if len(common) < lookback + 1:
            return {
                **base,
                "found": False,
                "reason": "insufficient_common_dates",
                "start": common[0] if common else None,
                "end": common[-1] if common else None,
                "observations": max(0, len(common) - 1),
                "required_price_observations": lookback + 1,
                "available_common_price_observations": len(common),
                "metrics": {
                    "cumulative_return": None,
                    "annualized_volatility": None,
                    "max_drawdown": None,
                },
                "correlations": [],
                "curve": [],
                "holdings": holdings,
            }

        window = common[-(lookback + 1):]
        calendar_window = [day for day in self.calendar if window[0] <= day <= window[-1]]
        missing = len(calendar_window) - len(window)
        if missing:
            return {**base, "found": False, "reason": "missing_market_sessions",
                    "start": window[0], "end": window[-1], "observations": 0,
                    "missing_sessions": missing, "metrics": {}, "correlations": [],
                    "curve": [], "holdings": holdings,
                    "note": "所选区间存在停牌或缺失报价，无法按连续交易日计算组合风险。请缩短区间或调整股票。"}
        closes_by_symbol: dict[str, list[float]] = {}
        returns_by_symbol: dict[str, list[float]] = {}
        for symbol in active:
            prices = dict(self._visible[symbol])
            closes = [prices[day] for day in window]
            closes_by_symbol[symbol] = closes
            returns_by_symbol[symbol] = self._daily_returns(closes)

        # Buy-and-hold: each stock is normalized at the first common close and
        # the fixed initial weights are applied; there is no daily rebalancing.
        equity: list[float] = []
        for index, _day in enumerate(window):
            equity.append(math.fsum(
                weight * (closes_by_symbol[symbol][index] / closes_by_symbol[symbol][0])
                for symbol, weight in zip(selected, weights_list) if weight > 0
            ))
        # The contract fixes t0 at exactly 1.0 even when a tolerated weight
        # vector sums to 1 within 1e-8 but not bit-exactly.
        equity[0] = 1.0
        portfolio_returns = self._daily_returns(equity)
        correlations = []
        for i, left in enumerate(active):
            for right in active[i + 1:]:
                correlations.append({
                    "left": left,
                    "right": right,
                    "value": self._correlation(
                        returns_by_symbol[left], returns_by_symbol[right]
                    ),
                })
        metrics = {
            "cumulative_return": equity[-1] - 1.0,
            "annualized_volatility": self._sample_volatility(portfolio_returns),
            "max_drawdown": self._max_drawdown(equity),
        }
        return {
            **base,
            "found": True,
            "start": window[0],
            "end": window[-1],
            "observations": len(portfolio_returns),
            "price_observations": len(window),
            "metrics": metrics,
            "correlations": correlations,
            "curve": [{"date": day, "equity": value} for day, value in zip(window, equity)],
            "holdings": holdings,
        }
