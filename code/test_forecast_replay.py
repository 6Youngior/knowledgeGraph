"""Verify the published forecast keeps actual prices behind the reveal route."""
import os
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from forecast_replay import ForecastReplay

ROOT = Path(__file__).resolve().parents[1]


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
