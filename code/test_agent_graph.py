"""Graph projections use the real local snapshot. No model, network or keys."""
from pathlib import Path
import unittest

from agent_graph import peer_evidence


DATA = Path(__file__).resolve().parents[1] / "data"
DAY = "2026-12-11"


class DatedPeerTests(unittest.TestCase):
    def test_both_sides_have_visible_evidence(self):
        before = peer_evidence(DATA, DAY, "寒武纪", "2026-08-24", "AI加速芯片")
        after = peer_evidence(DATA, DAY, "688256", "2026-08-25", "ai-chip")
        prior = {r["symbol"] for r in before["peers"]}
        self.assertEqual(prior, {"688041.SH", "603893.SH"})
        self.assertNotIn("688049.SH", str(before))
        self.assertEqual({r["symbol"] for r in after["peers"]} - prior, {"688049.SH"})
        for result in (before, after):
            self.assertEqual(result["status"], "matched")
            for peer in result["peers"]:
                self.assertNotEqual(result["symbol"], peer["symbol"])
                for shared in peer["shared"]:
                    for key, symbol in (("target_evidence", result["symbol"]),
                                        ("peer_evidence", peer["symbol"])):
                        doc = shared[key]
                        self.assertEqual(doc["symbol"], symbol)
                        self.assertEqual(doc["category_id"], "ai-chip")
                        self.assertLessEqual(doc["available_at"], result["as_of"])
                        self.assertTrue(doc["quote"] and doc["source_id"])
                        self.assertTrue(doc["url"].endswith(f'#page={doc["page"]}'))

    def test_sector_and_relationships_are_not_substitutable(self):
        # 寒武纪 disclosed sales to 中科曙光, not common accelerator-chip business.
        self.assertNotIn("603019.SH", {p["symbol"] for p in peer_evidence(DATA, DAY, "寒武纪")["peers"]})
        result = peer_evidence(DATA, DAY, "寒武纪", business="光模块")
        self.assertEqual((result["status"], result["total"], result["peers"]), ("not_found", 0, []))
        self.assertFalse(result["target_evidence"])

    def test_multi_business_company_preserves_all_shared_evidence(self):
        full = peer_evidence(DATA, DAY, "浪潮信息", limit=12)
        selected = peer_evidence(DATA, DAY, "浪潮信息", business="AI服务器", limit=12)
        self.assertGreater(len(full["peers"][0]["shared"]), 1)
        self.assertTrue(all([a["category_id"] for a in p["shared"]] == ["ai-server"]
                            for p in selected["peers"]))
        self.assertLess(selected["total"], full["total"])
        first = peer_evidence(DATA, DAY, "浪潮信息", limit=2)
        second = peer_evidence(DATA, DAY, "浪潮信息", limit=2, offset=first["next_offset"])
        self.assertEqual(first["peers"] + second["peers"], full["peers"][:4])

    def test_cutoff_and_bounds(self):
        late = peer_evidence(DATA, "2026-12-13", "英威腾")
        self.assertEqual(late["as_of"], DAY)
        self.assertEqual(late["requested_as_of"], "2026-12-13")
        for bad in (dict(as_of="2026-12-12"), dict(as_of="20261210"), dict(limit=13),
                    dict(limit=0), dict(limit=True), dict(offset=-1), dict(business="随机业务")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                peer_evidence(DATA, DAY, "英威腾", **bad)
