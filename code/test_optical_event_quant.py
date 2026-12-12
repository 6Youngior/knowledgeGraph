import unittest
from datetime import date, timedelta

from optical_event_quant import measure, select


class OpticalAudit(unittest.TestCase):
    def setUp(self):
        days = [date(2026, 3, 2) + timedelta(days=i) for i in range(45)]
        self.days = [d.isoformat() for d in days if d.weekday() < 5]
        self.event = {"event_id": "test", "event_date": self.days[21],
                      "published_at": self.days[21] + "T08:30:00+08:00"}
        self.companies = [
            {"symbol": s, "role": role, "evidence": [{"available_at": self.days[20]}]}
            for s, role in zip("ABCDEF", ("module", "component", "chip",
                                           "research", "unknown", "module"))
        ]
        self.history = {"calendar": self.days, "series": {
            s: [[day, {20: m, 21: 9999, 22: 100, 27: end}.get(i, 100)]
                for i, day in enumerate(self.days)]
            for s, m, end in (("A", 110, 110), ("B", 109, 105), ("C", 160, 110),
                              ("D", 110, 500), ("E", 110, 50), ("F", 108, 102))}}

    def audit(self):
        return measure(self.event, self.companies, self.history)

    def test_cost_and_horizon(self):
        report = self.audit()
        r, counts = report["replay"], report["selection"]["counts"]
        self.assertEqual(r["status"], "complete")
        self.assertEqual((r["entry_date"], r["exit_date"]), (self.days[22], self.days[27]))
        self.assertAlmostEqual(r["module_pct"], 6)
        self.assertAlmostEqual(r["peer_pct"], 5)
        self.assertAlmostEqual(r["gap_pp"], 1)
        self.assertAlmostEqual(r["module_net_pct"], 106 * .999 / 1.001 - 100)
        self.assertEqual([counts[k] for k in ("research", "unknown", "distinct_peers",
                                               "matched", "total")], [1, 1, 1, 2, 6])

    def test_no_future_needed(self):
        frozen = self.audit()["selection"]
        self.history["calendar"] = self.days[:21]
        for rows in self.history["series"].values():
            del rows[21:]
        self.assertEqual(frozen, select(self.event, self.companies[::-1], self.history))
        self.assertEqual(self.audit()["replay"]["status"], "insufficient_window")

    def test_future_and_undated_labels_ineligible(self):
        self.companies[1]["evidence"][0]["available_at"] = self.days[20] + "T18:00:00Z"
        self.companies[2]["evidence"] = []
        report = self.audit()
        self.assertEqual(report["selection"]["counts"]["unknown"], 3)
        self.assertEqual(report["replay"]["status"], "unmatched")
        self.assertIsNone(report["replay"]["gap_pp"])

    def test_missing_prior_price(self):
        self.history["series"]["A"][4][1] = float("nan")
        del self.history["series"]["B"]
        sel = self.audit()["selection"]
        self.assertEqual(sel["counts"]["missing_module"], 1)
        self.assertEqual(sel["counts"]["missing_peer"], 1)
        self.assertEqual(sel["pairs"][0]["peer"], "C")

    def test_missing_future_quote_no_rematch_or_survivor_mean(self):
        frozen = self.audit()["selection"]
        del self.history["series"]["A"][23]
        report = self.audit()
        self.assertEqual(frozen, report["selection"])
        r = report["replay"]
        self.assertEqual((r["status"], r["valid_pairs"], r["missing_pairs"]),
                         ("missing_quotes", 1, 1))
        self.assertIsNone(r["gap_pp"])

    def test_weekend(self):
        self.event.update(event_date="2026-04-04", published_at="2026-04-04T00:00:00Z")
        report = self.audit()
        self.assertEqual(report["selection"]["prior_session"], "2026-04-03")
        self.assertEqual(report["replay"]["entry_date"], "2026-04-06")

    def test_reject_bad_input(self):
        with self.assertRaises(ValueError):
            select(self.event, self.companies * 2, self.history)
        self.event["published_at"] = self.days[21] + "T21:00:00Z"
        with self.assertRaises(ValueError):
            self.audit()


if __name__ == "__main__":
    unittest.main()
