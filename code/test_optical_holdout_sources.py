"""Check source eligibility without reading new predictions or reviews, or fetching PDFs."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

DATA = Path(__file__).resolve().parents[1] / "data"
HERE = DATA / "optical_holdout"
FROZEN = {
    "cold": "833e004791777853101daa3dc693238b9617234dd9195991d9a54fbb67ed4b20",
    "temporal": "82004164ac7a65dbdc1e93417eae3d1c9c1244d169af11390fd46106dde5cea9",
}


class OpticalSourceFreeze(unittest.TestCase):
    def test_holdout_before_scoring(self):
        pool = json.loads((DATA / "universe.json").read_text(encoding="utf-8"))["securities"]
        optical = {r["symbol"] for r in pool if r.get("segment") == "光互联"}
        catalogue = [json.loads(s) for s in (DATA / "corpus/documents.jsonl")
                     .read_text(encoding="utf-8").splitlines() if s.strip()]
        seen_2024 = {r["symbol"] for r in catalogue if "2024年年度报告" in r["title"]}
        self.assertEqual(optical & seen_2024, {"300308.SZ"})
        prior = [DATA / "corpus/documents.jsonl", DATA / "knowledge_graph.json",
                 DATA / "final_graph/graph.json", DATA / "final_graph/research_graph.json",
                 DATA / "optical_events/relations.json", DATA / "optical_roles/predictions.json",
                 DATA / "optical_roles/reviews.json", DATA / "optical_retrieval/judgments.json",
                 DATA / "optical_retrieval/result.json"]
        evidence = "\n".join(p.read_text(encoding="utf-8") for p in prior)
        hashes = set()
        for group, digest in FROZEN.items():
            src = (HERE / group / "manifest.json").read_text(encoding="utf-8")
            self.assertEqual(hashlib.sha256(src.encode()).hexdigest(), digest)
            rows = json.loads(src)
            symbols = {r["symbol"] for r in rows}
            if group == "cold":
                prefix, year, n = "H", 2025, 6
                self.assertTrue(symbols.isdisjoint({r["symbol"] for r in pool + catalogue}))
            else:
                prefix, year, n = "T", 2024, 5
                self.assertEqual(symbols, optical - seen_2024)
            self.assertEqual(len(symbols), n)
            self.assertEqual(len(rows), n)
            for i, r in enumerate(rows, 1):
                self.assertEqual(r["doc_id"], f"{prefix}{i:02d}")
                self.assertTrue(r["complete"])
                self.assertEqual(r["version_status"], "original_filing")
                self.assertIn(str(year), r["title"])
                self.assertNotIn("摘要", r["title"])
                day = datetime.fromtimestamp(r["announcement_time_ms"] / 1000,
                                             timezone(timedelta(hours=8))).date().isoformat()
                self.assertEqual({r[k] for k in ("published_at", "available_at", "disclosure_date")}, {day})
                self.assertTrue(f"{year+1}-03-01" <= day <= f"{year+1}-04-30")
                self.assertEqual(r["url"].lower(),
                                 f"https://static.cninfo.com.cn/finalpage/{day}/{r['announcement_id']}.pdf")
                self.assertEqual(r["id"], "src:filing-" + r["pdf_sha256"][:24])
                self.assertNotIn(r["pdf_sha256"], hashes)
                hashes.add(r["pdf_sha256"])
                for key in ("announcement_id", "id", "pdf_sha256", "text_sha256"):
                    self.assertFalse(r[key] in evidence, f"{r['doc_id']}: prior {key} match")


if __name__ == "__main__":
    unittest.main()
