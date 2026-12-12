import json
import unittest
from unittest.mock import patch

import optical_event_graph as graph
import optical_sensitivity as audit
from optical_event_quant import HISTORY, measure


class OpticalSensitivity(unittest.TestCase):
    def setUp(self):
        self.history = json.loads(HISTORY.read_text(encoding="utf-8"))
        event = graph.events()[0]
        packet = graph.optical_event(event["event_id"], event["event_date"])
        self.event, self.rows = packet["event"], packet["companies"]

    def test_pre_only_and_order_invariance(self):
        with patch.object(audit, "reveal", side_effect=AssertionError):
            plans = audit.audit()
        self.assertTrue(all("replay" not in p for p in plans))
        prior = plans[0]["prior_session"]
        h = self.history
        h["calendar"] = [d for d in h["calendar"] if d <= prior]
        h["series"] = {s: [r for r in rows if r[0] <= prior]
                       for s, rows in h["series"].items()}
        self.assertEqual(plans[0], audit.design(self.event, self.rows[::-1], h))

    def test_unselected_peer_missing_quote_blocks_common_panel(self):
        p = audit.design(self.event, self.rows, self.history)
        unused = next(s for s, w in p["designs"]["nearest"]["peer_weights"].items() if not w)
        day = audit.reveal(p, self.history)["entry_date"]
        rows = self.history["series"][unused]
        rows[:] = [r for r in rows if r[0] != day]
        self.assertEqual(p, audit.design(self.event, self.rows, self.history))
        self.assertEqual(audit.reveal(p, self.history),
                         dict(status="missing_quotes", missing=[unused]))

    def test_boundary_ties_and_no_extrapolation(self):
        peers = {"a": 1, "b": 1, "c": 5}
        self.assertEqual(audit._interpolate(1, peers), {"a": .5, "b": .5})
        self.assertEqual(audit._interpolate(2, peers), {"a": .375, "b": .375, "c": .25})
        self.assertEqual(audit._interpolate(5, peers), {"c": 1})
        for x in (0, 6):
            self.assertEqual(audit._interpolate(x, peers), {})

    def test_unmatched(self):
        rows = [c for c in self.rows if c["role"] == "module"]
        plan = audit.design(self.event, rows, self.history)
        self.assertEqual(audit.reveal(plan, self.history), dict(status="unmatched"))

    def test_frozen_archive(self):
        plans = audit.audit(True)
        self.assertEqual([len(p["supported"]) for p in plans], [0, 2, 1, 1])
        self.assertEqual(plans[-1]["replay"], {"status": "insufficient_window"})
        # nearest, equal, each endpoint, supported nearest and blend (pp)
        expected = [
            [-2.63, -12.31, -22.00, -2.63, None, None],
            [5.72, 1.78, -10.05, 13.61, 3.72, 7.99],
            [-6.35, -5.94, -4.70, -7.17, -8.75, -9.92],
        ]
        for p, values in zip(plans[:3], expected):
            gaps = p["replay"]["net_gap_pp"]
            keys = ["nearest", "equal", "only:300394.SZ", "only:688498.SH",
                    "supported_nearest", "supported_blend"]
            self.assertEqual([None if gaps[k] is None else round(gaps[k], 2) for k in keys], values)
            packet = graph.optical_event(p["event_id"], p["event_date"])
            ref = measure(packet["event"], packet["companies"], self.history)
            self.assertAlmostEqual(gaps["nearest"], ref["replay"]["net_gap_pp"])
            self.assertAlmostEqual(gaps["equal"], (gaps[keys[2]] + gaps[keys[3]]) / 2)
            if p["supported"]:
                blend = p["designs"]["supported_blend"]
                self.assertAlmostEqual(blend["max_abs_pre_gap_pp"], 0)
                for weights in blend["by_module"].values():
                    self.assertAlmostEqual(sum(weights.values()), 1)
                    self.assertTrue(all(0 <= w <= 1 for w in weights.values()))


if __name__ == "__main__":
    unittest.main()
