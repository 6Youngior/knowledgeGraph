import json
import unittest

import optical_role_audit as audit


class OpticalRoles(unittest.TestCase):
    def test_text_only(self):
        self.assertEqual(audit.decide(["公司主营光收发模块的生产和销售"]), "module")
        self.assertEqual(audit.decide(["公司销售光器件。公司向客户提供光模块代工服务"]), "assembly")
        self.assertEqual(audit.decide(["公司销售激光器芯片，用于光模块"]), "chip")
        self.assertEqual(audit.decide(["公司采购光模块。销售费用"]), "unknown")
        self.assertEqual(audit.decide(["公司主要产品包括光模块。公司生产销售光器件"]), "unknown")

    def test_dates_and_identity(self):
        day, title = next(iter(audit.PERIODS.items()))
        docs = [dict(symbol=s, complete=True, title=title, version_status="original_filing",
                     available_at=day, published_at=day) for s in audit.SYMBOLS]
        for key in ("published_at", "available_at"):
            with self.assertRaises(ValueError):
                audit.cohort([dict(docs[0], **{key: "2026-05-07"})] + docs[1:], day, title)
        self.assertEqual(audit.cohort(docs, day, title), docs)
        with self.assertRaises(ValueError):
            audit.cohort(docs + docs[:1], day, title)
        d = dict(symbol="S", id="A", pdf_sha256="X", pages=5)
        for source, count in [("B", 1), ("A", 4)]:
            with self.assertRaises(ValueError):
                audit.graph_pages(dict(symbol="S", evidence=[
                    dict(source_id=source, pdf_sha256="X", page=p+1) for p in range(count)]), d)

    def test_disagreement_not_counted_as_abstention(self):
        a = dict(role="module", reason="a", pages=[1])
        self.assertIsNone(audit.review(dict(pages=2), [a, dict(a, role="chip")]))
        with self.assertRaises(ValueError):
            audit.review(dict(pages=2), [a, dict(a, pages=[3])])
        row = {"m": {"role": "module", "pages": [1]}}
        result = audit.metrics([(row, None), (row, "unknown")], "m")
        self.assertEqual(result["assigned_all"], 2)
        self.assertEqual(result["assigned_scored"], 1)
        self.assertEqual(result["overassigned"], 1)
        self.assertIsNone(result["known_recall"])

    def test_pinned_run_and_current_graph(self):
        pred, reviews = audit.load("predictions.json"), audit.load("reviews.json")
        self.assertEqual(audit.score(pred, reviews), audit.load("summary.json"))
        catalogue = list(map(json.loads, (audit.DATA / "corpus/documents.jsonl").read_text(
            encoding="utf-8").splitlines()))
        for day, title in audit.PERIODS.items():
            docs = audit.cohort(catalogue, day, title)
            rows = [r for r in pred["rows"] if r["as_of"] == day]
            self.assertEqual([d["id"] for d in docs], [r["id"] for r in rows])
            for r, d, g in zip(rows, docs, audit.graph.classify(day), strict=True):
                self.assertEqual(r["graph"], dict(role=g["role"], pages=audit.graph_pages(g, d)))
                self.assertEqual(r["graph_pages_rules"]["pages"], r["graph"]["pages"])
                self.assertLessEqual(len(r["search_rules"]["pages"]), audit.CAP)
                for k in ("pdf_sha256", "text_sha256", "pages", "published_at", "available_at"):
                    self.assertEqual(r[k], d[k])
        pred["rows"][0]["graph"]["role"] = "corrupt"
        with self.assertRaises(ValueError):
            audit.score(pred, reviews)


if __name__ == "__main__":
    unittest.main()
