"""Verify the published forecast keeps actual prices behind the reveal route."""
import os
import tempfile
import unittest
import json
from pathlib import Path

from fastapi.testclient import TestClient

from forecast_replay import ForecastReplay

ROOT = Path(__file__).resolve().parents[1]


class HistoricalClosingPriceTests(unittest.TestCase):
    def test_all_stocks_use_the_same_calendar_endpoints(self):
        with tempfile.TemporaryDirectory() as scratch:
            data = Path(scratch)
            folder = data / "final_forecast"
            folder.mkdir()
            snapshot = {"schema_version": "fingraph-forecast-v1", "build_id": "unit",
                        "market_as_of": "2024-06-28", "horizon": 5}
            (folder / "forecast.json").write_text(json.dumps(snapshot), encoding="utf-8")
            (folder / "history.json").write_text(json.dumps({
                **snapshot, "calendar": ["2024-06-24", "2024-06-25", "2024-06-26", "2024-06-27", "2024-06-28"],
                "series": {"A": [["2024-06-25", 10], ["2024-06-26", 11], ["2024-06-27", 12], ["2024-06-28", 15]],
                           "B": [["2024-06-24", 3], ["2024-06-27", 4], ["2024-06-28", 7]]},
            }), encoding="utf-8")
            market = ForecastReplay(data, "2024-06-27")
            self.assertEqual(market.closing_prices("2024-06-27", ["A", "B"], sessions=2), {
                "start_date": "2024-06-25", "end_date": "2024-06-27", "sessions": 2,
                "closes": {"A": [10, 12], "B": None},
            })
            with self.assertRaises(ValueError):
                market.closing_prices("2024-06-28", ["A"], sessions=2)
            context = market.market_context("latest", ["A", "B"])
            self.assertEqual(context["dates"], ["2024-06-24", "2024-06-25", "2024-06-26", "2024-06-27"])
            self.assertEqual(context["stocks"][1]["close"], [3, None, None, 4])
            self.assertIsNone(context["stocks"][1]["return_5d_pct"])
            with self.assertRaises(ValueError):
                market.market_context("2024-06-28", ["A"])


@unittest.skipUnless((ROOT / "data/final_forecast/forecast.json").is_file(), "requires the published research snapshot")
class ForecastReplayTests(unittest.TestCase):
    def test_history_and_graph_are_cut_at_forecast_date(self):
        os.environ.setdefault("PYTHON_DOTENV_DISABLED", "1")
        from app import create_app

        with TestClient(create_app(ROOT / "data", persist=False)) as client:
            index = client.get("/api/forecast/dates").json()
            self.assertEqual(index["latest"], index["dates"][-1])
            day = index["dates"][0]
            preview = client.get(f"/api/forecast/{day}").json()
            self.assertTrue(preview["predictions"])
            self.assertNotIn("outcomes", preview)
            self.assertNotIn("evaluation", preview)
            self.assertNotIn("actual_pct", preview["predictions"][0])
            self.assertTrue(all(d <= day for series in preview["history"] for d in series["dates"]))
            self.assertTrue(all(s["available_at"] <= day for s in preview["graph"]["sources"]))
            actual = client.get(f"/api/forecast/{day}/outcome").json()
            self.assertEqual(len(actual["dates"]), 5)
            self.assertTrue(actual["outcomes"])
            self.assertTrue(all(d > day for d in actual["dates"]))
            self.assertEqual(client.get(f"/api/forecast/{index['latest']}/outcome").status_code, 404)
            self.assertEqual(client.get(f"/api/forecast/{day}?graph_symbol=invalid").status_code, 404)

    def test_historical_session_cannot_reveal_later_prices(self):
        replay = ForecastReplay(ROOT / "data")
        days = replay.dates()["dates"]
        cutoff = ForecastReplay(ROOT / "data", days[0])
        self.assertEqual(cutoff.dates()["dates"], [days[0]])
        with self.assertRaises(KeyError):
            cutoff.predict(days[1])
        with self.assertRaises(KeyError):
            cutoff.reveal(days[0])

    def test_historical_peer_output_is_available_in_offline_web_service(self):
        os.environ.setdefault("PYTHON_DOTENV_DISABLED", "1")
        from app import create_app

        with TestClient(create_app(ROOT / "data", persist=False)) as client:
            options = client.get("/api/stocks/peers/options").json()
            self.assertIn("2025-09-30", options["dates"])
            self.assertTrue(any(company["symbol"] == "603893.SH" for company in options["companies"]))
            self.assertEqual(options["dates"][-1], ForecastReplay(ROOT / "data").dates()["market_as_of"])
            certain = client.get("/api/stocks/peers", params={
                "as_of": "2023-06-30", "business": "光模块",
                "symbols": "300308.SZ,300502.SZ,300570.SZ,300394.SZ,688498.SH",
            })
            self.assertEqual(certain.status_code, 200)
            self.assertEqual([row["symbol"] for row in certain.json()["ranked"]],
                             ["300502.SZ", "300570.SZ", "300308.SZ"])
            self.assertEqual(certain.json()["start_date"], "2023-06-21")
