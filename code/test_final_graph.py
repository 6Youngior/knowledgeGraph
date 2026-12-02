"""Focused regressions for dated graph sources and business evidence."""
import unittest
from datetime import date, timedelta

from final_graph import EVIDENCE_DAYS, GraphHistory, SCHEMA_VERSION
from final_graph_extract import candidates


class DatedGraphTests(unittest.TestCase):
    def test_cutoff_uses_published_revision_and_hides_later_sources(self):
        def source(identifier, visible_date):
            return {"id": identifier, "symbol": "000977.SZ", "title": identifier,
                    "published_at": visible_date, "available_at": visible_date}

        sources = [source("earlier filing", "2024-03-01"), source("later filing", "2024-08-01")]
        observations = [{"symbol": "000977.SZ", "category_id": "server", "available_at": row["available_at"],
                         "source_id": row["id"], "page": 6, "quote": row["title"], "url": "https://example.test/doc"}
                        for row in sources]
        history = GraphHistory({"schema_version": SCHEMA_VERSION,
                                "companies": [{"symbol": "000977.SZ", "name": "浪潮信息"}],
                                "categories": [{"id": "server", "label": "服务器", "group": "computing",
                                                "group_label": "基础设施"}],
                                "reports": sources, "observations": observations})
        self.assertEqual(history.categories_at("2024-02-29"), {})
        snapshot = history.snapshot("2024-07-31")
        self.assertEqual(snapshot["timeline"], ["2024-03-01"])
        self.assertEqual(snapshot["edges"][0]["evidence"], "earlier filing")
        self.assertEqual([row["title"] for row in snapshot["sources"]], ["earlier filing"])
        self.assertEqual(history.snapshot("2024-08-01")["edges"][0]["evidence"], "later filing")
        expiry = date(2024, 8, 1) + timedelta(days=EVIDENCE_DAYS + 1)
        self.assertEqual(history.categories_at(expiry), {})

    def test_product_row_rejects_zero_current_revenue(self):
        page = "营业收入构成\n本期金额  上期金额\n分产品\n服务器及部件    0.00    100.00\n分地区\n"
        self.assertEqual(list(candidates([(1, page)], "浪潮信息", "000977.SZ")), [])
        actual_sale = page.replace("0.00    100", "20.00    100", 1)
        self.assertEqual([row[:2] for row in candidates([(1, actual_sale)], "浪潮信息", "000977.SZ")],
                         [("server", 1)])


if __name__ == "__main__":
    unittest.main()
