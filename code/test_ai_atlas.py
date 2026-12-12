import json
from pathlib import Path
import unittest

from ai_atlas import atlas, _source

DATA = Path(__file__).resolve().parents[1] / "data"


class AtlasTests(unittest.TestCase):
    def test_membership_is_not_a_universe_expansion(self):
        result = atlas(DATA, "2026-11-14")
        self.assertEqual(result["counts"], dict(a_pool=38, a_reference=13, hk_reference=12, unmapped=4))
        pool = {r["symbol"] for r in json.loads((DATA / "universe.json").read_text(encoding="utf-8"))["securities"]
                if r["collection"] == "A_primary" and r["market"] == "A"}
        self.assertEqual(pool, {r["symbol"] for r in result["companies"] if r["scope"] == "a_pool"})
        for r in result["companies"]:
            if r["scope"] == "unmapped":
                self.assertTrue(all(r[k] is None for k in
                                    ("symbol", "market", "exchange", "security_url", "symbol_verified_at")))
            else:
                self.assertEqual(r["exchange"], {"SH": "SSE", "SZ": "SZSE", "HK": "HKEX"}[r["symbol"][-2:]])
                self.assertEqual(r["market"], "HK" if r["scope"] == "hk_reference" else "A")
                self.assertTrue(r["security_url"].startswith("https://"))
            self.assertTrue(r["edges"])
            for edge in r["edges"]:
                self.assertTrue(edge["url"].startswith("https://"))
                self.assertTrue(edge["quote"].strip())

    def test_relations_are_not_interchangeable(self):
        rows = atlas(DATA, "2026-11-14")["companies"]
        self.assertEqual({(r["name"], e["relation"]) for r in rows for e in r["edges"]
                          if e["target"] == "DeepSeek-R1"}, {("百度集团", "千帆上架"), ("DeepSeek", "发布")})
        self.assertEqual({(r["name"], r["scope"]) for r in rows for e in r["edges"]
                          if e["target"] == "GLM-5"}, {("摩尔线程", "a_reference"), ("智谱", "hk_reference")})

    def test_cutoff_covers_product_and_security_proof(self):
        for cutoff, name, visible in [
            ("2026-01-07", "智谱", False), ("2026-01-08", "MiniMax", False),
            ("2026-02-11", "智谱", False), ("2026-02-12", "智谱", True),
            ("2026-03-23", "小米集团", False), ("2026-03-24", "小米集团", True),
            ("2026-05-21", "联想集团", False), ("2026-05-22", "联想集团", True),
            ("2026-08-28", "比亚迪", False), ("2026-08-29", "比亚迪", True),
        ]:
            with self.subTest(cutoff=cutoff, name=name):
                rows = atlas(DATA, cutoff)["companies"]
                self.assertEqual(name in {r["name"] for r in rows}, visible)
                for row in rows:
                    self.assertLessEqual(row["symbol_verified_at"] or "", cutoff)
                    for edge in row["edges"]:
                        self.assertLessEqual(edge["available_at"], cutoff)

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            atlas(DATA, "20261114")
        with self.assertRaises(ValueError):
            _source("https://static.cninfo.com.cn/finalpage/2026-08-29/1225531835.PDF", "2026-08-28", {})
        with self.assertRaises(ValueError):
            _source("https://www.hkexnews.hk.example/test", "2026-08-29", {})
        with self.assertRaises(ValueError):
            _source("src:test", None, {"src:test": {"text": "模型适配"}}, "供应商")


if __name__ == "__main__":
    unittest.main()
