"""Ledger arithmetic, settlement constraints and public privacy checks."""
from unittest import TestCase, main

from shadow_ledger import account, block, charged, load_report, lot, read, run, sanitize, FOLDER
from shadow_trial import local_path


class AccountTests(TestCase):
    def test_lots_fees_and_bands(self):
        self.assertEqual(lot("688001.SH", 199), 0)
        self.assertEqual(lot("688001.SH", 213), 213)
        self.assertEqual(lot("300001.SZ", 213), 200)
        self.assertEqual(charged(1000, 10), 501)
        self.assertEqual(charged(1_000_000, 10), 2000)
        self.assertEqual(block("000001.SZ", 1005, 1106, None, "buy"), "upper_close")
        self.assertIsNone(block("000001.SZ", 1005, 1106, None, "sell"))
        self.assertEqual(block("300001.SZ", 1000, 800, None, "sell"), "lower_close")
        self.assertEqual(block("688001.SH", 1000, 1201, None, "buy"), "outside_standard_band")
        self.assertEqual(block("688001.SH", 1000, 901, "one_price", "sell"), "one_price")

    def test_sizing_is_decided_at_signal_not_fill(self):
        days = list(range(6))
        s = "000001.SZ"
        prices = {d: {s: 1000 if d == 0 else 1050} for d in days}
        row = account(days, prices, {}, {0: {s: .95}}, 0, details=True)
        self.assertEqual(row["fills_fen"][0], [1, s, "buy", 95000, 1050, 99750])
        self.assertEqual(row["cost_cny"], 1995)
        self.assertEqual(row["end_cash_cny"], 998005)
        self.assertEqual(row["net_nav_pct"], -.1995)

    def test_exit_delay_blocks_reentry(self):
        days = list(range(11))
        s = "000001.SZ"
        prices = {d: {s: 1000 if d < 5 else 900} for d in days}
        row = account(days, prices, {}, {0: {s: .95}, 5: {s: .95}}, 0, details=True)
        self.assertEqual(row["blocked"], [[5, s, "sell", "lower_close"], [6, "*", "buy", "previous_book_pending"]])
        self.assertEqual(row["fills_fen"][-1][0], 6)
        pending = account(days[:6], prices, {}, {0: {s: .95}}, 0)
        self.assertEqual(pending["not_liquidated"], {s: 95000})
        self.assertEqual(pending["sell_fills"], 0)

    def test_all_phases_and_archived_digest(self):
        self.assertRaises(ValueError, load_report, "2026-12-10")
        r = load_report()
        w = read(FOLDER / "public_result.json")["windows"]
        self.assertEqual(r["card_digests"], [a["card_digest"] for a in w])
        for paths in r["paths"].values():
            self.assertEqual([len(p["signals"]) for p in paths], [4, 3, 3, 3, 3])
            self.assertEqual(sorted(s for p in paths for s in p["signals"]), r["dates"][:-5])
            for p in paths:
                self.assertNotIn("fills_fen", p)
                self.assertNotIn("blocked", p)
                self.assertEqual(p["buy_fills"] - p["sell_fills"], p["unliquidated_count"])
                self.assertAlmostEqual(p["net_nav_pct"], p["largest_pool_days_contribution_pp"]
                                       + p["other_days_contribution_pp"], places=6)
        if local_path().is_file():
            self.assertEqual(sanitize(run()), r)


if __name__ == "__main__":
    main()
