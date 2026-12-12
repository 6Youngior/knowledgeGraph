import json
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

    def test_primary_announcements_temporal_and_semantic(self):
        ceiling = "2026-12-12"
        lookup = lambda query, day, **kwargs: industry.search(DATA, day, ceiling, query, **kwargs)
        product = "1.6T 光模块"
        self.assertEqual(lookup(product, "2026-04-24").total, 0)
        self.assertEqual(lookup(product, "2026-04-25").rows[0].relation, "量产出货")
        self.assertEqual(lookup(product, "2026-10-23").total, 1)
        self.assertEqual(lookup(product, "2026-10-24").total, 2)
        self.assertEqual(lookup(product, "2026-12-09").total, 3)
        rows = lookup(product, "2026-12-10").rows
        self.assertEqual(len(rows), 4)
        sample = rows[0]
        self.assertEqual((sample.company, sample.relation, sample.source_kind, sample.page, sample.scope),
                         ("铭普光磁", "样品验证", "exchange_filing", 14, "a_reference"))
        self.assertEqual(sample.published_on, "2026-12-09")
        self.assertEqual(sample.available_at, "2026-12-10")
        self.assertEqual(industry.read(DATA, "2026-12-09", ceiling, sample.evidence_id).total, 0)
        self.assertEqual(industry.read(DATA, "2026-12-10", ceiling, sample.evidence_id).rows, [sample])
        self.assertTrue(all(row.claim_scope == "product" and "订单" not in row.relation for row in rows))

        company_orders = lookup("公司总体订单", "2026-12-10")
        self.assertEqual(company_orders.total, 2)
        self.assertTrue(all(row.claim_scope == "company" for row in company_orders.rows))
        outlook = lookup("NPO", "2026-12-10", relation="预计批量出货").rows[0]
        self.assertEqual((outlook.company, outlook.statement), ("新易盛", "outlook"))
        data = industry.Disclosure.model_validate(json.loads((DATA / "ai_atlas/disclosures.json").read_bytes())[0])
        with self.assertRaises(ValueError):
            industry.Disclosure.model_validate({**data.model_dump(), "relation": "取得订单"})

    def test_atlas_snapshot_and_fixed_pool_are_unchanged(self):
        info = industry.atlas(DATA, "2026-11-14")
        self.assertEqual(sum(info["counts"].values()), 67)
        self.assertEqual(sum(len(item["edges"]) for item in info["companies"]), 95)
        pool = industry.GraphHistory.for_peer_research(DATA).companies
        self.assertEqual(len(pool), 38)
        self.assertNotIn("002902.SZ", pool)
