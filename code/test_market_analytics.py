"""Focused numerical tests for the standalone MarketAnalytics module."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from market_analytics import InvalidMarketData, MarketAnalytics

START = date(2026, 1, 1)


def _sessions(count: int) -> list[str]:
    return [(START + timedelta(days=i)).isoformat() for i in range(count)]


def _write_market(
    root: Path,
    series: dict[str, list[tuple[str, float]]],
    *,
    available_at: str = "2026-01-01",
    csv_text: str | None = None,
    manifest_override: dict | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    if csv_text is None:
        lines = ["symbol,date,close"]
        for symbol, rows in series.items():
            for day, close in rows:
                lines.append(f"{symbol},{day},{close}")
        csv_text = "\n".join(lines) + "\n"
    prices_path = root / "prices.csv"
    prices_path.write_text(csv_text, encoding="utf-8", newline="\n")
    prices_sha = hashlib.sha256(prices_path.read_bytes()).hexdigest()
    metadata = []
    for symbol, rows in series.items():
        metadata.append({
            "symbol": symbol,
            "company": {"A": "Alpha", "B": "Beta", "C": "Gamma", "SHORT": "Short"}.get(
                symbol, symbol
            ),
            "source_url": f"https://example.invalid/{symbol}",
            "source_sha256": "0" * 64,
            "adjustment": "qfq",
            "data_start": rows[0][0],
            "data_end": rows[-1][0],
            "rows": len(rows),
            "retrieved_at": "2026-01-01",
        })
    manifest = {
        "schema_version": "research-market-v1",
        "available_at": available_at,
        "prices_file": "prices.csv",
        "prices_sha256": prices_sha,
        "series": metadata,
    }
    if manifest_override:
        manifest.update(manifest_override)
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return root


def _max_drawdown(values: list[float]) -> float:
    peak = values[0]
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        worst = min(worst, value / peak - 1.0)
    return worst


def _volatility(values: list[float]) -> float:
    returns = [values[i] / values[i - 1] - 1.0 for i in range(1, len(values))]
    return statistics.stdev(returns) * math.sqrt(252)


class MarketAnalyticsTests(unittest.TestCase):
    def test_overview_cutoff_and_snapshot_gate(self):
        days = _sessions(70)
        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), {
                "A": [(day, 100.0 + i) for i, day in enumerate(days)],
                "B": [(day, 200.0 + i) for i, day in enumerate(days)],
            })
            analytics = MarketAnalytics(root, as_of="2026-02-01")
            overview = analytics.overview()
            self.assertTrue(overview["found"])
            self.assertEqual(overview["universe_size"], 2)
            self.assertEqual(overview["market_as_of"], "2026-02-01")
            self.assertTrue(all(item["visible_end"] <= "2026-02-01"
                                for item in overview["coverage"]))
            self.assertEqual(overview["source_market"],
                             "current_qfq_snapshot_retrospective")

            rows = analytics.stock_metrics(["A"], lookback=20)
            self.assertEqual(len(rows), 1)
            self.assertLessEqual(rows[0]["end"], "2026-02-01")

            before = MarketAnalytics(root, as_of="2025-12-31")
            self.assertFalse(before.overview()["found"])
            self.assertEqual(before.stock_metrics(["A"]), [])
            blocked = before.portfolio(["A", "B"], lookback=20)
            self.assertFalse(blocked["found"])
            self.assertEqual(blocked["reason"], "snapshot_not_available")

            with self.assertRaises(InvalidMarketData):
                MarketAnalytics(root, as_of="2999-01-01")

    def test_stock_metrics_formulas_and_missing_values(self):
        days = _sessions(70)
        series = {
            "A": [(day, float(100 + i)) for i, day in enumerate(days)],
            "SHORT": [(day, float(50 + i)) for i, day in enumerate(days[:10])],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), series)
            analytics = MarketAnalytics(root, as_of="2026-11-14")
            row = analytics.stock_metrics(["A"], lookback=20)[0]
            closes = [float(100 + i) for i in range(70)]
            expected_vol = statistics.stdev(
                [closes[i] / closes[i - 1] - 1.0 for i in range(50, 70)]
            ) * math.sqrt(252)
            self.assertAlmostEqual(row["return_20d"], closes[-1] / closes[-21] - 1.0)
            self.assertAlmostEqual(row["return_60d"], closes[-1] / closes[-61] - 1.0)
            self.assertAlmostEqual(row["volatility_annualized"], expected_vol)
            self.assertEqual(row["max_drawdown"], 0.0)
            self.assertEqual(row["observations"], 20)

            short = analytics.stock_metrics(["SHORT"], lookback=20)[0]
            self.assertIsNone(short["return_20d"])
            self.assertIsNone(short["return_60d"])
            self.assertIsNone(short["volatility_annualized"])
            self.assertIsNone(short["max_drawdown"])
            self.assertEqual(short["observations"], 0)
            self.assertEqual(short["missing_sessions"], 21)

    def test_portfolio_is_buy_and_hold_not_daily_rebalanced(self):
        days = _sessions(21)
        prices = {
            "A": [100.0 * (1.01 ** i) for i in range(21)],
            "B": [100.0 * (1.02 ** i) for i in range(21)],
            "C": [100.0 * (0.99 ** i) for i in range(21)],
        }
        weights = [0.5, 0.3, 0.2]
        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), {
                symbol: list(zip(days, closes)) for symbol, closes in prices.items()
            })
            result = MarketAnalytics(root, as_of="2026-11-14").portfolio(
                ["A", "B", "C"], weights=weights, lookback=20
            )
            self.assertTrue(result["found"])
            self.assertEqual(result["observations"], 20)
            self.assertEqual(result["price_observations"], 21)
            self.assertEqual(len(result["curve"]), 21)
            self.assertEqual(result["curve"][0]["equity"], 1.0)
            self.assertEqual(result["start"], days[0])
            self.assertEqual(result["end"], days[-1])

            expected_final = sum(
                weight * (closes[-1] / closes[0])
                for weight, closes in zip(weights, prices.values())
            )
            self.assertAlmostEqual(
                result["metrics"]["cumulative_return"], expected_final - 1.0
            )
            self.assertAlmostEqual(
                result["metrics"]["annualized_volatility"],
                _volatility([row["equity"] for row in result["curve"]]),
            )
            self.assertAlmostEqual(
                result["metrics"]["max_drawdown"],
                _max_drawdown([row["equity"] for row in result["curve"]]),
            )

            daily_rebalanced = 1.0
            for i in range(1, 21):
                daily_return = sum(
                    weight * (closes[i] / closes[i - 1] - 1.0)
                    for weight, closes in zip(weights, prices.values())
                )
                daily_rebalanced *= 1.0 + daily_return
            self.assertNotAlmostEqual(expected_final, daily_rebalanced, places=6)

    def test_portfolio_common_dates_correlations_and_insufficient_data(self):
        days = _sessions(22)
        a = [(day, 100.0 + i) for i, day in enumerate(days)]
        b = [(day, 0.8 * close) for day, close in a]
        gap = [(day, close) for i, (day, close) in enumerate(b) if i != 3]
        c = [(day, 50.0) for day in days]
        short = [(day, float(50 + i)) for i, day in enumerate(days[:10])]
        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), {"A": a, "B": b, "C": c, "SHORT": short, "GAP": gap})
            analytics = MarketAnalytics(root, as_of="2026-11-14")
            result = analytics.portfolio(
                ["A", "B", "C"], weights=[0.4, 0.3, 0.3], lookback=20
            )
            self.assertTrue(result["found"])
            self.assertEqual(result["observations"], 20)
            self.assertEqual(result["curve"][0]["equity"], 1.0)
            self.assertEqual(result["start"], days[1])
            self.assertEqual(result["end"], days[-1])
            correlations = {
                (item["left"], item["right"]): item["value"]
                for item in result["correlations"]
            }
            self.assertAlmostEqual(correlations[("A", "B")], 1.0, places=10)
            self.assertIsNone(correlations[("A", "C")])
            self.assertIsNone(correlations[("B", "C")])

            missing = analytics.portfolio(["A", "GAP"], lookback=20)
            self.assertFalse(missing["found"])
            self.assertEqual(missing["reason"], "missing_market_sessions")
            self.assertEqual(missing["missing_sessions"], 1)
            zero = analytics.portfolio(["A", "GAP"], weights=[1, 0], lookback=20)
            self.assertTrue(zero["found"])
            self.assertAlmostEqual(zero["metrics"]["cumulative_return"], a[-1][1] / a[1][1] - 1)
            self.assertEqual(zero["correlations"], [])

            insufficient = analytics.portfolio(["A", "SHORT"], lookback=20)
            self.assertFalse(insufficient["found"])
            self.assertEqual(insufficient["reason"], "insufficient_common_dates")
            self.assertEqual(insufficient["observations"], 9)
            self.assertEqual(insufficient["metrics"]["cumulative_return"], None)

    def test_bad_inputs_and_integrity_verification(self):
        days = _sessions(25)
        base_series = {
            "A": [(day, 100.0 + i) for i, day in enumerate(days)],
            "B": [(day, 200.0 + i) for i, day in enumerate(days)],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), base_series)
            analytics = MarketAnalytics(root, as_of="2026-11-14")
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "UNKNOWN"])
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "A"])
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "B"], weights=[0.5, 0.6])
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "B"], weights=[True, 0.0])
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "B"], weights=[float("nan"), 0.0])
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "B"], weights=[-0.1, 1.1])
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "B"], weights=[0.5, 0.5], lookback=True)
            with self.assertRaises(ValueError):
                analytics.portfolio(["A", "B"], lookback=19)
            with self.assertRaises(ValueError):
                analytics.stock_metrics(["A"], lookback=253)

        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), base_series)
            duplicate = (root / "prices.csv").read_text(encoding="utf-8")
            duplicate += "A,2026-01-01,100\n"
            _write_market(
                root,
                base_series,
                csv_text=duplicate,
                manifest_override={"prices_sha256": hashlib.sha256(duplicate.encode()).hexdigest()},
            )
            with self.assertRaises(InvalidMarketData):
                MarketAnalytics(root, as_of="2026-11-14")

        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), base_series)
            bad = (root / "prices.csv").read_text(encoding="utf-8").replace(
                "2026-01-01", "2026-1-01", 1
            )
            _write_market(
                root,
                base_series,
                csv_text=bad,
                manifest_override={"prices_sha256": hashlib.sha256(bad.encode()).hexdigest()},
            )
            with self.assertRaises(InvalidMarketData):
                MarketAnalytics(root, as_of="2026-11-14")

        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), base_series)
            bad = (root / "prices.csv").read_text(encoding="utf-8").replace(
                "A,2026-01-01,100.0", "A,2026-01-01,-1.0", 1
            )
            _write_market(
                root,
                base_series,
                csv_text=bad,
                manifest_override={"prices_sha256": hashlib.sha256(bad.encode()).hexdigest()},
            )
            with self.assertRaises(InvalidMarketData):
                MarketAnalytics(root, as_of="2026-11-14")

        with tempfile.TemporaryDirectory() as tmp:
            root = _write_market(Path(tmp), base_series)
            tampered = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            tampered["prices_sha256"] = "0" * 64
            (root / "manifest.json").write_text(
                json.dumps(tampered), encoding="utf-8"
            )
            with self.assertRaises(InvalidMarketData):
                MarketAnalytics(root, as_of="2026-11-14")

        with tempfile.TemporaryDirectory() as outer:
            root = _write_market(Path(outer) / "market", base_series)
            outside = Path(outer) / "outside_prices.csv"
            outside.write_text("symbol,date,close\nA,2026-01-01,100\n", encoding="utf-8")
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            manifest["prices_file"] = "../outside_prices.csv"
            (root / "manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )
            with self.assertRaises(InvalidMarketData):
                MarketAnalytics(root, as_of="2026-11-14")


if __name__ == "__main__":
    unittest.main()
