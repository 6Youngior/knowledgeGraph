import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from forward_receipt import ARCHIVE, HISTORICAL, PENDING, SHANGHAI, digest, lock, save_new, settle


class PaperReceiptTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 14, 16, tzinfo=SHANGHAI)
        self.after = self.now.replace(day=21)
        self.forecast = json.loads((ARCHIVE / "forecast.json").read_bytes())
        self.history = json.loads((ARCHIVE / "history.json").read_bytes())

    def mock_future(self):
        # Synthetic dates and flat prices, strictly test-only, never written as real predictions.
        days = [f"2026-12-{n}" for n in (14, 15, 16, 17, 18, 21)]
        self.forecast.update(market_as_of=days[0], latest_date=days[0],
                             dates={days[0]: self.forecast["dates"]["2026-11-12"]})
        self.history.update(market_as_of=days[-1], calendar=days,
                            series={s: [[d, 10] for d in days] for s in self.history["series"]})
        return lock(self.forecast, now=self.now)

    def test_demo_never_promoted(self):
        with self.assertRaises(ValueError):
            lock(self.forecast, now=self.now)
        receipt = lock(self.forecast, now=self.now, demo=True)
        result = settle(receipt, digest(receipt), self.history, now=self.now)
        self.assertEqual(result["kind"], HISTORICAL)
        self.assertEqual((result["entry"], result["exit"]), ("2026-10-20", "2026-10-26"))
        self.assertEqual(result["results"]["with_graph"]["final_cash_cny"], 951448.04)

    def test_no_future_no_overwrite(self):
        receipt = self.mock_future()
        self.assertEqual(receipt["kind"], PENDING)
        with self.assertRaises(ValueError):
            lock(self.forecast, now=self.now.replace(hour=14))
        with self.assertRaises(ValueError):
            settle(receipt, digest(receipt), self.history, now=self.now)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "receipt.json"
            save_new(p, receipt)
            with self.assertRaises(FileExistsError):
                save_new(p, receipt)
            self.assertEqual(digest(json.loads(p.read_bytes())), digest(receipt))

    def test_flat_market_charges_both_sides(self):
        receipt = self.mock_future()
        result = settle(receipt, digest(receipt), self.history, now=self.after)
        for row in result["results"].values():
            self.assertEqual(row["cost_cny"], 1900)
            self.assertEqual(row["net_return_pct"], -.19)

    def test_altered_signal_or_terms_rejected(self):
        receipt = self.mock_future()
        committed = digest(receipt)
        receipt["rows"][0]["with_graph"] = 1.
        with self.assertRaises(ValueError):
            settle(receipt, committed, self.history, now=self.after)
        receipt["terms"]["per_side_bps"] = 0
        with self.assertRaises(ValueError):
            settle(receipt, digest(receipt), self.history, now=self.after)

    def test_missing_exit_stays_pending(self):
        receipt = self.mock_future()
        self.history["calendar"].pop()
        self.history["market_as_of"] = self.history["calendar"][-1]
        with self.assertRaisesRegex(ValueError, "pending"):
            settle(receipt, digest(receipt), self.history, now=self.after)

    def test_missing_symbol_fails_closed(self):
        receipt = self.mock_future()
        self.history["series"].pop(next(iter(self.history["series"])))
        with self.assertRaises(KeyError):
            settle(receipt, digest(receipt), self.history, now=self.after)
        self.forecast["dates"]["2026-12-14"]["predictions"].pop()
        with self.assertRaises(ValueError):
            lock(self.forecast, now=self.now)


if __name__ == "__main__":
    unittest.main()
