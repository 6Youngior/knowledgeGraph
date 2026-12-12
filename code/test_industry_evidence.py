import tempfile
import unittest
from pathlib import Path

import industry_evidence as industry

DATA = Path(__file__).resolve().parents[1] / "data"


class IndustryTests(unittest.TestCase):
    def query(self, query, as_of="2026-11-14", **args):
        return industry.search(DATA, as_of, "2026-11-14", query, **args)

    def test_prefix_normalization_scope_role_and_limit(self):
        r = self.query("液冷", scope="a_pool", relation="业务披露", limit=2)
        self.assertGreater(r.total, len(r.rows))
        self.assertEqual(len(r.rows), 2)
        self.assertTrue(all(row.page and row.quote and row.scope == "a_pool" for row in r.rows))
        result = self.query("01810.HK", scope="hk_reference", relation="发布")
        self.assertEqual(result.rows[0].company, "小米集团")
        self.assertEqual(result.rows[0].page, 3)
        self.assertEqual(result.rows[0].source_kind, "exchange_filing")
        self.assertEqual(self.query("01810.HK", scope="a_pool").total, 0)
        self.assertEqual(self.query("DeepSeek-R1", relation="订单").total, 0)
        self.assertEqual(self.query("DeepSeek-R1", relation="发布").rows[0].company, "DeepSeek")

    def test_current_date_rejected_and_missing_distinct(self):
        for args in [{"as_of": "2026-11-15"}, {"as_of": "20261114"}, {"limit": 13}, {"limit": True},
                     {"scope": "unknown"}, {"relation": ".."}]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.query("液冷", **args)
        with tempfile.TemporaryDirectory() as temp:
            r = industry.search(Path(temp), "2026-11-14", "2026-11-14", "液冷")
            self.assertEqual((r.status, r.total, r.rows), ("archive_unavailable", 0, []))
