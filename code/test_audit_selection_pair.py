"""Hand-check cancellations, timing, missing data and the first-release archive."""
import json
import unittest

from audit_selection_pair import ARCHIVE, REPORT, build, compare, summarize


class SelectionPairTests(unittest.TestCase):
    def test_common_sleeve_cancels_and_entry_shift_is_paired(self):
        # A is held in both. B doubles before t+1; C doubles from t+5 to t+6.
        graph, price = dict(A=3, B=2, C=1), dict(A=3, B=1, C=2)
        marks = [dict(A=1, B=1, C=1), dict(A=5, B=2, C=1),
                 dict(A=3, B=2, C=1), dict(A=6, B=2, C=2)]
        self.assertEqual(compare(graph, price, marks, 2),
                         dict(replaced_slots=1, target_pp=50, next_close_pp=-50))

    def test_split_boundary_and_unchanged_book(self):
        graph, price = dict(A=3, B=1, C=1), dict(A=3, B=2, C=1)
        marks = [dict(A=1, B=1, C=1)] * 3 + [dict(A=1, B=1, C=2)]
        self.assertEqual(compare(graph, price, marks, 2),
                         dict(replaced_slots=.5, target_pp=0, next_close_pp=25))
        self.assertEqual(compare(graph, graph, marks, 2)["replaced_slots"], 0)

    def test_do_not_drop_unpriced_selections_or_change_the_universe(self):
        g, p = dict(A=2, B=1), dict(A=1, B=2)
        for missing in range(4):
            marks = [dict(A=1, B=1) for _ in range(4)]
            del marks[missing]["B"]
            with self.assertRaisesRegex(ValueError, "selected quote"):
                compare(g, p, marks, 1)
        with self.assertRaisesRegex(ValueError, "candidate sets"):
            compare(g, dict(A=2), [], 1)

    def test_zero_difference(self):
        self.assertEqual(summarize([0] * 13), dict(mean_pp=0, block_95_pp=[0, 0], positive=0, negative=0))

    def test_snapshot(self):
        report = build()
        self.assertEqual(report, json.loads((ARCHIVE / REPORT).read_bytes()))
        self.assertEqual((report["days"], report["predictions"], report["changed_days"]), (201, 7630, 198))
        self.assertEqual(report["rows"][-1]["dates"],
                         ["2026-11-04", "2026-11-05", "2026-11-11", "2026-11-12"])
        self.assertAlmostEqual(report["shift"]["mean_pp"],
                               report["next_close"]["mean_pp"] - report["target"]["mean_pp"], places=5)


if __name__ == "__main__":
    unittest.main()
