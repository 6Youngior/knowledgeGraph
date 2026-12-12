import json
import unittest
from unittest.mock import patch

import optical_calendar as audit
import optical_event_graph as graph
from optical_event_quant import HISTORY


class CalendarCheck(unittest.TestCase):
    def setUp(self):
        self.history = json.loads(HISTORY.read_text(encoding="utf-8"))
        self.events = graph.events()

    def run_first(self, reveal=True):
        return audit.study(self.events[0], self.events, self.history, reveal=reveal)

    def test_design_ignores_outcomes_and_future_calendar(self):
        with patch.object(audit, "measure", side_effect=AssertionError):
            plan = self.run_first(False)
            self.assertNotIn("net_gap_pp", json.dumps(plan))
            cutoff = self.events[0]["event_date"]
            h = self.history
            h["market_as_of"] = cutoff
            h["calendar"] = [d for d in h["calendar"] if d <= cutoff]
            h["series"] = {s: [q for q in rows if q[0] < cutoff]
                           for s, rows in h["series"].items()}
            self.assertEqual(plan, self.run_first(False))

    def test_rebuild_not_backfill_roles(self):
        may = audit.study(self.events[1], self.events, self.history, reveal=True)
        self.assertEqual([c["selection"]["counts"]["matched"] for c in may["controls"]],
                         [1, 1, 1, 0, 3])
        absent = may["controls"][3]
        self.assertEqual(absent["date"], "2026-03-12")
        self.assertEqual(absent["selection"]["prior_session"], "2026-03-11")
        self.assertEqual(absent["status"], "unmatched")
        self.assertEqual(absent["selection"]["counts"]["unknown"], 5)
        self.assertIsNone(absent["net_gap_pp"])

    def test_no_rescheduling_around_closed_or_blocked_days(self):
        cal = self.history["calendar"]
        cal.remove("2026-01-08")
        self.events.append({"event_date": "2025-12-29"})
        controls = self.run_first()["controls"]
        self.assertEqual(controls[1]["status"], "not_in_calendar")
        self.assertEqual(controls[2]["status"], "registered_overlap")
        self.assertEqual(len(controls), 5)
        cal[:] = [d for d in cal if not "2026-01-22" < d < "2026-02-05"]
        self.assertEqual(self.run_first()["controls"][0]["status"], "crosses_event")

    def test_missing_price_does_not_change_pairs_or_move_window(self):
        before = self.run_first()["controls"][0]
        peer = before["selection"]["pairs"][0]["peer"]
        rows = self.history["series"][peer]
        rows[:] = [q for q in rows if q[0] != before["entry_date"]]
        result = self.run_first()
        after = result["controls"][0]
        self.assertEqual(before["selection"], after["selection"])
        self.assertEqual(after["status"], "missing_quotes")
        self.assertIsNone(after["net_gap_pp"])
        self.assertEqual(result["summary"]["completed"], 4)

    def test_cutoff(self):
        self.history["market_as_of"] = "2026-11-01"
        with self.assertRaises(ValueError):
            self.run_first()

    def test_frozen_archive(self):
        reports = audit.audit(reveal=True)
        self.assertEqual(audit.WEEKS, (2, 4, 6, 8, 10))
        summaries = [r["summary"] for r in reports]
        self.assertEqual([r["completed"] for r in summaries], [5, 4, 5, 5])
        self.assertEqual([r["abs_at_least_actual"] for r in summaries], [4, 1, 4, None])
        self.assertEqual([round(r["median_pp"], 2) for r in summaries],
                         [-1.90, -3.08, -0.57, 0.76])
        self.assertEqual(summaries[3]["overlapping_holds"], [["2026-10-08", "2026-09-24"]])
        self.assertEqual(reports[3]["actual"]["status"], "insufficient_window")
        for r in reports:
            for c in r["controls"]:
                if c["status"] == "complete":
                    self.assertLess(c["exit_date"], r["event_date"])


if __name__ == "__main__":
    unittest.main()
