import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import pandas as pd
    from quant.final_forecast import publish
    from quant.final_model import forward_labels, peer_features
except ModuleNotFoundError as exc:
    if exc.name not in {"numpy", "pandas", "lightgbm"}:
        raise
    np = None


@unittest.skipUnless(np is not None, "requires optional quant environment")
class FinalForecastTest(unittest.TestCase):
    def test_outcome_is_separate_from_predictions_and_observes_exchange_sessions(self):
        calendar = pd.DatetimeIndex([
            "2025-12-31", "2026-01-05", "2026-01-06", "2026-01-07",
            "2026-01-08", "2026-01-09", "2026-01-12",
        ])
        close = pd.DataFrame({"000001.SZ": [10., 10.5, np.nan, 11., 11.5, 12., 13.]}, index=calendar)
        first, latest = calendar[0], calendar[-1]
        predictions = {
            day: [{"symbol": "000001.SZ", "name": "示例公司", "score": 0.04, "forecast_pct": [1, 2, 3, 4, 5]}]
            for day in (first, latest)
        }
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            report = publish(directory, close, "fixture", predictions, {}, "fixture")
            outcomes = json.loads((directory / "outcomes.json").read_text(encoding="utf-8"))
            history = json.loads((directory / "history.json").read_text(encoding="utf-8"))
        self.assertTrue(report["dates"]["2025-12-31"]["settled"])
        self.assertFalse(report["dates"]["2026-01-12"]["settled"])
        self.assertEqual(report["build_id"], outcomes["build_id"])
        self.assertEqual(report["build_id"], history["build_id"])
        self.assertNotIn("2026-01-12", outcomes["dates"])
        old = outcomes["dates"]["2025-12-31"]
        self.assertEqual(old["future_dates"][:2], ["2026-01-05", "2026-01-06"])
        self.assertEqual(old["outcomes"][0]["actual_pct"], [5., None, 10., 15., 20.])
        self.assertNotIn("actual_pct", report["dates"]["2025-12-31"]["predictions"][0])
        self.assertAlmostEqual(forward_labels(close)[-1].at[first, "000001.SZ"], 0.20)

    def test_peers_exclude_self_and_respect_first_public_date(self):
        calendar = pd.bdate_range("2025-02-03", periods=26)
        names = ("000001.SZ", "000002.SZ", "000003.SZ")
        close = pd.DataFrame(dict(zip(names, ([10.] * 26, [20.] * 25 + [24.], [50.] * 26))), index=calendar)
        visible_day = calendar[-1].date().isoformat()

        def membership(day, symbols):
            self.assertEqual(symbols, list(names))
            return {names[0]: {"chip"}, names[1]: {"chip"} if day >= visible_day else set(), names[2]: {"cloud"}}

        values = peer_features(close, membership)
        counts, returns = values["GRAPH_PEERS"], values["GRAPH_PEER_RETURN_20"]
        self.assertEqual(counts.iloc[-2].tolist(), [0., 0., 0.])
        self.assertTrue(returns.iloc[-2].isna().all())
        self.assertEqual(counts.iloc[-1].tolist(), [1., 1., 0.])
        self.assertAlmostEqual(returns.iloc[-1][names[0]], 0.20)
        self.assertAlmostEqual(returns.iloc[-1][names[1]], 0.0)
        self.assertTrue(np.isnan(returns.iloc[-1][names[2]]))


if __name__ == "__main__":
    unittest.main()
