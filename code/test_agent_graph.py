"""Graph projections use the real local snapshot. No model, network or keys."""
import json
from pathlib import Path
import sys
import unittest

from agent_graph import MAX_BYTES, peer_evidence

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    ClientSession = None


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


@unittest.skipUnless(ClientSession, "install code/requirements-agent.txt for stdio checks")
class PinnedGraphStdioTests(unittest.IsolatedAsyncioTestCase):
    async def _check(self, case):
        params = StdioServerParameters(
            command=sys.executable, args=["-B", str(DATA.parent / "code" / "mcp_server.py"),
                                          "--as-of", DAY, "--data-dir", str(DATA)],
            env={"PYTHONUTF8": "1", "FINGRAPH_WEB_RPC": "1", "FINGRAPH_OFFLINE": "1"},
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def query(name, **args):
                    response = await session.call_tool(name, args)
                    self.assertFalse(response.isError, response.content)
                    self.assertEqual(len(response.content), 1)
                    text = response.content[0].text
                    self.assertLessEqual(len(text.encode()), MAX_BYTES, name)
                    result = json.loads(text)
                    self.assertLessEqual(result["as_of"], args.get("as_of", DAY))
                    return result

                await case(query, session)

    async def test_read_only_and_strict_ceiling(self):
        async def check(query, session):
            schemas = {r.name: r for r in (await session.list_tools()).tools}
            for name, params in (
                ("business_peers", {"symbol": "寒武纪"}),
                ("industry_chain", {"symbol": "英威腾"}),
                ("market_events", {"kind": "政策"}),
                ("sector_connections", {"category": "AI 服务器"}),
                ("sector_rotation", {}), ("sector_timing", {"category": "server"}),
            ):
                with self.subTest(tool=name):
                    self.assertTrue(schemas[name].annotations.readOnlyHint)
                    self.assertFalse(schemas[name].annotations.openWorldHint)
                    result = await session.call_tool(name, dict(params, as_of="2026-12-12"))
                    self.assertTrue(result.isError)
            for name, args in (
                ("business_peers", {"symbol": "英威腾", "limit": 13}),
                ("industry_chain", {"symbol": "英威腾", "direct_offset": -1}),
                ("industry_chain", {"symbol": "英威腾", "depth": 3}),
                ("sector_connections", {"category": "AI 服务器", "window": 15}),
                ("market_events", {"kind": "未支持类型"}),
            ):
                with self.subTest(tool=name, args=args):
                    self.assertTrue((await session.call_tool(name, args)).isError)
        await self._check(check)

    async def test_chain_confidence_sources_and_separate_pages(self):
        async def check(query, session):
            prior = await query("industry_chain", symbol="国芯科技", as_of="2026-08-27")
            self.assertEqual(prior["status"], "not_found")
            self.assertFalse(prior["direct"] or prior["paths"] or prior["path_total"])
            self.assertNotIn("中芯国际", str(prior))
            current = await query("industry_chain", symbol="国芯科技", as_of="2026-08-28")
            self.assertIn(["688981.SH", "688262.SH", "600941.SH"], [r["symbols"] for r in current["paths"]])
            for path in current["paths"]:
                self.assertEqual(len(path["evidence"]), 2)
                for source, target, row in zip(path["symbols"], path["symbols"][1:], path["evidence"]):
                    self.assertEqual((source, target), (row["source"], row["target"]))
                    self.assertEqual(row["type"], "SUPPLIES")
                    self.assertLessEqual(row["available_at"], current["as_of"])
                    self.assertTrue(row["quote"] and row["url"].endswith(f'#page={row["page"]}'))
            first = await query("industry_chain", symbol="英威腾")
            second = await query("industry_chain", symbol="英威腾", direct_offset=first["next_direct_offset"],
                                 path_offset=first["next_path_offset"])
            self.assertEqual(first["direct_total"], len(first["direct"]) + len(second["direct"]))
            self.assertEqual(first["path_total"], len(first["paths"]) + len(second["paths"]))
            self.assertNotIn("600036.SH", first["customers"] + second["customers"])  # BID_WON
            self.assertIn("org:苏州新联电机有限公司", first["suppliers"])
            self.assertIn("org:常州市步云工控自动化股份有限公司", first["customers"])
            low = await query("industry_chain", symbol="贵州茅台")
            self.assertTrue(any(r["confidence"] == "low" for r in low["paths"]))
            strict = await query("industry_chain", symbol="贵州茅台", include_low_confidence=False)
            self.assertFalse(strict["paths"] or strict["direct"] or strict["supplier_total"])
        await self._check(check)

    async def test_sector_and_policy_dates_no_unfinished_outcomes(self):
        async def check(query, session):
            early = await query("sector_connections", category="AI服务器", as_of="2026-08-31")
            self.assertIsNone(early["flow"])
            self.assertFalse(early["flow_sources"])
            current = await query("sector_connections", category="ai-server", window=20)
            self.assertAlmostEqual(sum(current["flow"]["by_symbol_cny"].values()), current["flow"]["net_cny"])
            sources = {s["id"]: s for s in current["sources"]}
            self.assertEqual(set(current["members"]), set(current["member_citations"]))
            for overlap in current["overlaps"]:
                for code, refs in overlap["citations"].items():
                    self.assertEqual(set(refs), {"ai-server", overlap["category"]})
                    for ids in refs.values():
                        for sid in ids:
                            source = sources[sid]
                            self.assertEqual(source["symbol"], code)
                            self.assertTrue(source["page"] and source["url"] and source["quote"])
                            self.assertLessEqual(source["available_at"], current["as_of"])
            kwargs = {"symbol": "002334.SZ", "kind": "政策"}
            before = await query("market_events", **kwargs, as_of="2026-09-18")
            self.assertEqual(before["total"], 0)
            for day in ("2026-09-21", "2026-09-29", "2026-09-30"):
                result = await query("market_events", **kwargs, as_of=day)
                event, = result["events"]
                self.assertEqual(event["available_at"], "2026-09-21")
                self.assertNotIn("quote", event)  # summary is not a verbatim filing
                hit, = event["companies"]
                self.assertTrue(all(r["day"] <= event["day"] for r in hit["reasons"]))
                if day < "2026-09-30":
                    self.assertIsNone(hit["move"])
                else:
                    self.assertEqual(hit["move"]["end"], day)
            prior = await query("market_events", symbol="智谱", kind="技术", as_of="2026-02-11")
            self.assertFalse(prior["events"])
            self.assertNotIn("GLM-5", str(prior))
            after = await query("market_events", symbol="智谱", kind="技术", as_of="2026-02-12")
            by_code = await query("market_events", symbol="2513.HK", kind="技术", as_of="2026-02-12")
            self.assertEqual(after, by_code)
            release, = after["events"]
            self.assertEqual(release["title"], "GLM-5 发布")
            self.assertEqual(release["companies"][0]["symbol"], "02513.HK")
            self.assertEqual(release["companies"][0]["name"], "智谱")
            self.assertIsNone(release["companies"][0]["move"])
            rotation = await query("sector_rotation", as_of="2026-09-21")
            self.assertNotIn("snapshot", rotation)
            self.assertTrue(all(r["filing"]["available_at"] <= rotation["as_of"] for r in rotation["members"]))
            stats = await query("sector_timing", category="AI服务器", pool="expanded", limit=60,
                                as_of="2026-11-30")
            self.assertLessEqual(len(stats["recent"]), 10)
            self.assertIsNone(stats["recent"][-1]["next"])
            self.assertTrue(all(x["five"] is None for x in stats["recent"][-5:]))
        await self._check(check)

    async def test_large_records_page_without_breaking_model_json(self):
        async def check(query, session):
            for name, params, field, key in (
                ("business_peers", {"symbol": "中科曙光", "limit": 12}, "peers", "symbol"),
                ("market_events", {"kind": "财报", "limit": 30}, "events", "id"),
            ):
                seen = []
                offset = 0
                while offset is not None:
                    page = await query(name, offset=offset, **params)
                    self.assertTrue(page[field])
                    seen.extend(r[key] for r in page[field])
                    offset = page["next_offset"]
                    if offset is not None:
                        self.assertEqual(offset, len(seen))
                        self.assertLess(offset, page["total"])
                self.assertEqual(len(seen), len(set(seen)))
                self.assertEqual(len(seen), page["total"])
        await self._check(check)
