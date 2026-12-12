import json
import os
from pathlib import Path
from shutil import copyfile
import tempfile
import unittest

import disclosure_search as ds

DATA = Path(__file__).resolve().parents[1] / "data"
AFTER, CEILING = "2026-11-19", "2026-12-12"
SYMBOL, DOCUMENT = "300502.SZ", "1225678180.PDF"
QUERY = "回购 股数 成交总金额"


class DisclosureSearchTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.data/"ai_atlas").mkdir()
        for name in (ds.SPEC, Path("ai_atlas/disclosures.json")):
            copyfile(DATA/name, self.data/name)

    def search(self, when=AFTER, **kwargs):
        return ds.search(self.data, when, CEILING, **{"symbol": SYMBOL, "query": QUERY, **kwargs})

    def test_missing_date_scope_bad_arguments_and_document_matching(self):
        self.assertEqual(self.search().status, "archive_unavailable")
        for args in ({"symbol": "300502"}, {"document": "../admin.pdf"}, {"query": "？"},
                     {"limit": True}, {"limit": 6}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.search(**args)
        with self.assertRaises(ValueError):
            self.search("2026-12-13")
        known = ds.manifest(self.data)
        index = {}
        for name, (_, proof) in known.items():
            index[name] = {"sha256": proof["sha256"], "pages": [""] * proof["pages"]}
        index[DOCUMENT]["pages"][1] = "计划回购 100 元。\n\n  实际回购 3 股，成交总金额 50 元，不含手续费。"
        path = self.data / ds.INDEX
        path.parent.mkdir()
        path.write_text(json.dumps({"version": 1, "documents": index}))
        self.assertEqual(self.search("2026-11-18", document=DOCUMENT).status, "no_visible_documents")
        self.assertEqual(self.search(symbol="688256.SH", document=DOCUMENT).status, "no_visible_documents")
        self.assertEqual(self.search(query="钢材", document=DOCUMENT).status, "not_found")
        result = self.search(document=DOCUMENT.lower(), limit=1)
        self.assertEqual((result.status, result.visible_documents, result.searched_pages), ("matched", 1, 1))
        row = result.rows[0]
        self.assertEqual((row.page, row.available_at, row.document), (2, AFTER, DOCUMENT))
        self.assertIn("50 元", row.quote)

    def test_real_pdfs_and_no_future_graph_or_filing(self):
        pdfs = os.environ.get("FINGRAPH_TEST_DISCLOSURE_PDFS")
        if not pdfs:
            self.skipTest("optional real PDFs; see docs/industry-mcp.md")
        self.assertEqual(ds.build(self.data, Path(pdfs)), 141)
        from industry_evidence import search as graph
        has = lambda day: [(r.relation, r.page) for r in graph(DATA, day, CEILING, "1.6T 光模块", limit=12).rows
                           if r.url.endswith(DOCUMENT+"#page=1")]
        self.assertEqual(has("2026-11-18"), [])
        self.assertEqual(has(AFTER), [("大规模放量", 1)])
        self.assertEqual(self.search("2026-11-18", document=DOCUMENT).rows, [])
        hits = self.search(document=DOCUMENT, limit=1).rows
        self.assertEqual([row.page for row in hits], [2])
        for literal in ("4,216,253", "799,863,809.47", "不含交易费用", "回购方案"):
            self.assertIn(literal, hits[0].quote)
        self.assertEqual(self.search(symbol="300308.SZ", document=DOCUMENT).rows, [])
