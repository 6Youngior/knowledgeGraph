"""The public archive contains forecasts and aggregate evaluation only."""
import copy
from datetime import datetime
import json
import unittest
from unittest.mock import patch

from forward_receipt import SHANGHAI, digest
from shadow_inputs import source_rows, validate, sessions, source_url
from shadow_model import END, FOLDER, TRIAL, fit_model, predict, read_archive, solve
import shadow_public as public
from shadow_trial import infer_unsettled, local_path, read, settle_live, study


class ShadowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph, cls.original = read_archive()
        cls.model = read(FOLDER / "frozen_model.json")
        cls.report = read(FOLDER / "public_result.json")
        cls.signals = read(FOLDER / "public_signals.json")
        # Test-only extension made of flat prices. No exchange observations are distributed.
        days = list(sessions(TRIAL, END))
        overlap = cls.original["calendar"][-20:]
        series = {}
        for symbol, rows in cls.original["series"].items():
            quote = dict(rows)
            series[symbol] = {"bars": [quote[d] for d in overlap] + [quote[overlap[-1]]] * len(days),
                              "flags": {}, "response_sha256": "0" * 64, "url": source_url(symbol),
                              "retrieved": "2026-12-12T00:00:00+00:00"}
        series["688008.SH"]["bars"][0] += .2
        cls.raw = {"series": series, "calendar": days, "overlap": overlap, "schema": "fingragh-shadow-closes-v1",
                   "source_basis": "exchange_reported_close_no_total_return_adjustment"}
        cls.sha = digest(cls.raw)

    def test_public_and_optional_local_replay(self):
        self.assertEqual(fit_model(self.original, self.graph), self.model)
        self.assertEqual((self.model["n"], self.model["days"]), (30077, 883))
        self.assertEqual(solve([[2, 1], [1, 2]], [[5], [4]]), [[2], [1]])
        self.assertEqual(digest(self.signals), public.SIGNALS)
        self.assertEqual(digest(self.report), public.RESULT)
        self.assertEqual(self.report["signals_digest"], public.SIGNALS)
        self.assertEqual(self.report["summary"]["scored"], 16)
        self.assertEqual(self.report["summary"]["pending"], 5)
        self.assertNotIn('"ledger"', json.dumps(self.report))
        self.assertRaises(ValueError, public.trial.check_basis, self.raw)
        if local_path().is_file():
            self.assertEqual(public.verify(read(local_path())), self.report["summary"])
        else:
            synthetic = study(self.raw, self.sha)
            self.assertEqual(synthetic["summary"]["scored"], 16)
            self.assertEqual(synthetic["summary"]["with_graph"]["positive_windows"], 0)

    def test_public_mode_no_future(self):
        with patch("shadow_public.select", return_value=(FOLDER, False)):
            for i, expected in enumerate(self.signals["cards"]):
                day = expected["as_of"]
                signal = public.predict_day(day)
                self.assertEqual(signal["retrieval_mode"], "archived_derived")
                self.assertEqual(signal["coverage"], 38 if day == END else 37)
                self.assertEqual(signal["rows"], expected["rows"])
                obj = public.settled_through(day)
                self.assertEqual(obj["summary"]["scored"], max(i - 4, 0))
                self.assertTrue(all(d <= day for d in obj["issues"]))
                for window in obj["windows"]:
                    self.assertLessEqual(window["as_of"], day)
                    self.assertLessEqual(window.get("exit", day), day)
                    if window["status"] == "pending":
                        self.assertNotIn("trading", window)
                        self.assertNotIn("metrics", window)
            self.assertEqual(obj["summary"], self.report["summary"])

    def test_mismatched_price_basis_never_spliced(self):
        first = validate(self.raw, self.sha, self.original, TRIAL)
        self.assertEqual(first["excluded"], {"688008.SH": "overlap_mismatch_or_missing"})
        self.assertEqual(len(first["series"]["688008.SH"]), 1)
        self.assertEqual(len(first["isolated"]["688008.SH"]), 1)

    def test_predictions_do_not_require_outcomes(self):
        def allow_only(path):
            self.assertIn(path.name, {"public_signals.json", "frozen_model.json", "exchange_closes.json"})
            return read(path)
        with patch("shadow_trial.read", side_effect=allow_only):
            self.assertEqual(public.predict_day(TRIAL)["rows"], self.signals["cards"][0]["rows"])
        self.assertRaises(ValueError, public.predict_day, "2026-11-14")
        self.assertRaises(ValueError, public.predict_day, "2026-12-14")

    def test_no_sneak_peek(self):
        altered = copy.deepcopy(self.raw)
        for item in altered["series"].values():
            item["bars"][21:] = [None] * 20
        self.assertRaises(ValueError, validate, altered, self.sha, self.original, TRIAL)
        first = validate(self.raw, self.sha, self.original, TRIAL)
        current = validate(altered, digest(altered), self.original, END)
        days = current["calendar"]
        self.assertEqual(predict(self.model, current, self.graph, days, days.index(TRIAL)),
                         predict(self.model, first, self.graph, first["calendar"], len(first["calendar"])-1))


    def test_post_training_quotes_do_not_affect_fit(self):
        changed = copy.deepcopy(self.original)
        for rows in changed["series"].values():
            for row in rows:
                if row[0] > "2024-12-31":
                    row[1] = 0.
        self.assertEqual(fit_model(changed, self.graph), self.model)

    def test_wrong_symbol_and_gaps(self):
        fake = json.dumps({"code": "600000", "kline": []})
        self.assertRaises(ValueError, list, source_rows("600584.SH", fake))
        altered = copy.deepcopy(self.raw)
        altered["calendar"].pop(3)
        self.assertRaises(ValueError, validate, altered, digest(altered), self.original, TRIAL)

    def test_prospective_seal_blocks_backdating(self):
        now = datetime(2026, 12, 14, 16, tzinfo=SHANGHAI)
        self.assertRaises(ValueError, infer_unsettled, self.raw, self.sha, now)
        # Synthetic extra observations live only in this test.
        next_day = copy.deepcopy(self.raw)
        next_day["calendar"].append("2026-12-14")
        for v in next_day["series"].values():
            v["bars"].append(v["bars"][-1])
            v["retrieved"] = now.isoformat()
        receipt = infer_unsettled(next_day, digest(next_day), now)
        end = now.replace(day=21)
        mature = copy.deepcopy(next_day)
        mature["calendar"] += ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]
        for v in mature["series"].values():
            v["bars"] += [v["bars"][-1]] * 5
            v["retrieved"] = end.isoformat()
        result = settle_live(receipt, digest(receipt), next_day, mature, digest(mature), end)
        self.assertEqual(result["result"]["status"], "paper_only")
        self.assertEqual(result["result"]["trading"]["price_only"]["net_return_pct"], -.19)
        self.assertRaises(ValueError, settle_live, receipt, "bad", next_day, mature, digest(mature), end)


if __name__ == "__main__":
    unittest.main()
