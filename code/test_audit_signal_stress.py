"""Verify a tiny cash ledger by hand and the public snapshot end-to-end."""
import json
import unittest

from audit_signal_stress import ARCHIVE, REPORT, build, rebalance, simulate, weights


class SignalStressTests(unittest.TestCase):
    def test_tied_positions(self):
        scores = {"C": 5, "A": 10, "B": 5, "D": 1}
        self.assertEqual(weights(scores, "code", 2), {"A": .475, "B": .475})
        self.assertEqual(weights(scores, "split", 2), {"A": .475, "B": .2375, "C": .2375})
        with self.assertRaises(ValueError):
            weights({"A": float("nan")}, "split", 1)

    def test_trades_at_t_plus_one_and_closes_cash(self):
        # Signal-day price 1 -> next close 10. Only 10 -> 11 is captured.
        marks = {"t": {"A": 1}, "t1": {"A": 10}, "t2": {"A": 11}}
        result = simulate(list(marks), marks, {"t": {"A": .5}}, .001, keep=True)
        self.assertEqual(result["orders"], 2)
        self.assertEqual(result["cost_cny"], 1050)
        self.assertEqual(result["final_cash_cny"], 1_048_950)
        self.assertEqual(result["max_drawdown_pct"], -.05)
        self.assertEqual(result["trades"][0]["execution"], "t1")
        self.assertIsNone(result["trades"][-1]["signal"])
        with self.assertRaises(ValueError):
            simulate(list(marks), marks, {"t1": {"A": .5}}, .001)

    def test_minimum_fee_and_netting(self):
        cash, units, _, fee, n = rebalance(1000, {}, {"A": 5}, {"A": .5}, .001)
        self.assertEqual((cash, units, fee, n), (495, {"A": 100}, 5, 1))
        _, _, total, fee, n = rebalance(500, units, {"A": 5}, {"A": .5}, .001)
        self.assertEqual((total, fee, n), (0, 0, 0))

    def test_no_silent_missing_prices(self):
        for day in (1, 2, 3):
            marks = {d: {"A": 1} for d in range(4)}
            marks[day] = {}
            with self.assertRaises(ValueError):
                simulate(list(marks), marks, {0: {"A": .95}}, .001)

    def test_snapshot(self):
        report = build()
        self.assertEqual(report, json.loads((ARCHIVE / REPORT).read_bytes()))
        self.assertEqual((report["signal_days"], report["forecast_rows"]), (201, 7630))
        self.assertEqual(report["cutoff_ties"], {"with_graph": 73, "price_volume": 27})
        self.assertEqual(len(report["scenarios"]), 30)
        self.assertEqual([r["decisions"] for r in report["complete_periods"]], [40] * 5)
        self.assertEqual(report["groups"][0]["positive"], 3)
        self.assertEqual(report["groups"][0]["ahead_of_price"], 4)
        for m, result in report["scenarios"][0]["results"].items():
            self.assertEqual(len(result["nav"]), len(report["nav_dates"]), m)
            self.assertAlmostEqual(result["nav"][-1] * 1e6, result["final_cash_cny"], places=2)
            self.assertLess(abs(sum(t["fee_cny"] for t in result["trades"]) - result["cost_cny"]), .22)


if __name__ == "__main__":
    unittest.main()
