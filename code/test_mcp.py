"""Real SDK stdio calls: protocol, temporary refresh, schemas and cutoff.

The synthetic fixture has exact expected counts.  The real seed graph is used
only for structural/source checks, never as a fixed answer key.
"""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

from graph_store import GraphStore, write_json

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False

ROOT = Path(__file__).resolve().parents[1]


def tool_value(result):
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(next(c.text for c in result.content if c.type == "text"))


def make_synthetic_data():
    """Create a small base graph whose event has no stock path yet."""
    temp = tempfile.TemporaryDirectory()
    data = Path(temp.name)
    base_source = {
        "id": "src:base", "title": "base", "publisher": "fixture",
        "text": "Base event source", "published_at": "2024-01-01",
        "retrieved_at": "2024-01-02T00:00:00+08:00",
    }
    graph = {
        "meta": {"title": "MCP fixture"},
        "nodes": [
            {"id": "model:base", "label": "BaseModel", "type": "Model", "source_ids": ["src:base"]},
        ],
        "edges": [],
        "events": [
            {"id": "event:base", "title": "Base event", "date": "2024-01-10",
             "event_at": "2024-01-10", "disclosed_at": "2024-01-10",
             "entity_id": "model:base", "source_ids": ["src:base"]},
        ],
    }
    write_json(data / "knowledge_graph.json", graph)
    write_json(data / "sources.json", [base_source])
    return temp, data


def new_extraction():
    text = "NewProduct supports BaseModel. NewCo produces NewProduct. NewCo is listed as NEW.SH."
    document = {
        "id": "src:new", "title": "new", "publisher": "fixture", "text": text,
        "published_at": "", "retrieved_at": "2024-02-02T00:00:00+08:00",
        "url": "https://fixture.test/new",
    }
    extraction = {
        "entities": [
            {"id": "product:new", "label": "NewProduct", "type": "Product", "source_ids": ["src:new"]},
            {"id": "company:new", "label": "NewCo", "type": "Company", "source_ids": ["src:new"]},
            {"id": "stock:new", "label": "NewStock", "type": "Stock", "source_ids": ["src:new"],
             "properties": {"symbol": "NEW.SH", "market": "SH", "currency": "CNY",
                            "listing_date": "2024-02-01"}},
        ],
        "relations": [
            {"source": "product:new", "target": "model:base", "type": "SUPPORTS_MODEL",
             "evidence": "NewProduct supports BaseModel", "source_ids": ["src:new"],
             "disclosed_at": "2024-02-02", "relation_group": "adaptation"},
            {"source": "company:new", "target": "product:new", "type": "PRODUCES",
             "evidence": "NewCo produces NewProduct", "source_ids": ["src:new"],
             "disclosed_at": "2024-02-02", "relation_group": "direct"},
            {"source": "company:new", "target": "stock:new", "type": "LISTED_AS",
             "evidence": "NewCo is listed as NEW.SH", "source_ids": ["src:new"],
             "disclosed_at": "2024-02-02", "relation_group": "direct"},
        ],
        "events": [],
    }
    return document, extraction


@unittest.skipUnless(MCP_AVAILABLE, "install code/requirements-agent.txt for MCP integration checks")
class McpIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, as_of, callback, data_dir=None):
        env = {"PYTHONUTF8": "1", "FINGRAPH_AS_OF": as_of}
        if data_dir is not None:
            env["FINGRAPH_DATA_DIR"] = str(data_dir)
        params = StdioServerParameters(
            command=sys.executable, args=[str(ROOT / "code" / "mcp_server.py")],
            cwd=str(ROOT), env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await callback(session)

    async def test_quant_result_is_hidden_until_its_available_date(self):
        temp, data = make_synthetic_data()
        self.addCleanup(temp.cleanup)
        (data / "quant").mkdir()
        write_json(data / "quant/baseline.json", {
            "schema_version": "quant-baseline-v1", "available_at": "2024-02-02",
            "feature_as_of": "2024-02-01", "model": "fixture", "engine": "Qlib",
            "horizon_trading_days": 5, "capture": {"stocks": [{}, {}]}, "segments": {},
            "latest_ranking": [{"rank": 1, "symbol": "A", "score": 0.3},
                               {"rank": 1, "symbol": "B", "score": 0.3}],
        })

        async def before(session):
            result = tool_value(await session.call_tool("quant_research", {}))
            self.assertFalse(result["found"])
            self.assertNotIn("ranking", result)

        async def after(session):
            result = tool_value(await session.call_tool("quant_research", {"limit": 2}))
            self.assertTrue(result["found"])
            self.assertEqual([row["rank"] for row in result["ranking"]], [1, 1])
            self.assertEqual(result["available_at"], "2024-02-02")

        await self.exercise("2024-02-01", before, data)
        await self.exercise("2024-02-02", after, data)

    async def test_current_seed_graph_structure_and_sources(self):
        async def check(session):
            tools = await session.list_tools()
            self.assertEqual({t.name for t in tools.tools}, {
                "overview", "search_entities", "related_stocks", "read_source",
                "price_history", "company_financials", "entity_relations", "quant_research",
                "screen_stocks", "analyze_portfolio", "five_day_forecast", "historical_peer_review",
                "search_historical_filings", "read_historical_filing", "historical_filing_financials",
                "historical_peer_financial_review",
            })
            overview = tool_value(await session.call_tool("overview", {}))
            self.assertIn("knowledge", overview)
            self.assertIn("financial_data", overview)
            related = await session.call_tool("related_stocks", {"event_id": "event:glm5-release"})
            self.assertFalse(related.isError)
            value = tool_value(related)
            self.assertTrue(value["found"])
            # Formal seed graph: structural/source checks only.  Do not encode
            # the current two GLM stocks as a permanent answer key.
            for stock in value["stocks"]:
                self.assertTrue(stock["paths"])
                for path in stock["paths"]:
                    for edge in path["edges"]:
                        self.assertTrue(edge["sources"])
            self.assertTrue(tool_value(await session.call_tool("search_entities", {"query": "GLM-5"}))["entities"])
            relations = tool_value(await session.call_tool("entity_relations", {"entity_id": "model:glm5"}))
            self.assertTrue(relations["found"])
            self.assertTrue(relations["relations"])
        await self.exercise("2026-11-11", check)

    async def test_historical_peer_workflow_restates_dates_and_evidence(self):
        async def check(session):
            review = await session.call_tool("historical_peer_review", {
                "as_of": "2026-06-30", "business": "通用处理器",
                "candidates": ["688041.SH", "688047.SH", "688008.SH", "688256.SH", "688608.SH"],
            })
            self.assertFalse(review.isError)
            result = tool_value(review)
            self.assertEqual((result["start_date"], result["end_date"]), ("2026-06-23", "2026-06-30"))
            rows = result["ranked"]
            self.assertTrue(rows)
            values = [row["five_day_change_pct"] for row in rows]
            self.assertEqual(values, sorted(values, reverse=True))
            for row in rows:
                self.assertLessEqual(row["evidence"]["available_at"], result["as_of"])
                self.assertIn("#page=", row["evidence"]["url"])
            later = await session.call_tool("historical_peer_review", {
                "as_of": "2026-07-01", "business": "通用处理器",
            })
            self.assertTrue(later.isError)
        await self.exercise("2026-06-30", check)

    async def test_historical_peer_financials_requires_visible_matching_period(self):
        async def check(session):
            arguments = {"business": "芯片封装与测试", "period_end": "2026-06-30",
                         "candidates": ["002185.SZ", "002156.SZ", "600584.SH", "688362.SH", "688008.SH"]}
            early = tool_value(await session.call_tool("historical_peer_financial_review", {**arguments, "as_of": "2026-08-24"}))
            late = tool_value(await session.call_tool("historical_peer_financial_review", {**arguments, "as_of": "2026-09-02"}))
            self.assertEqual([row["symbol"] for row in early["ranked"]], ["002185.SZ", "600584.SH"])
            self.assertEqual([row["symbol"] for row in early["without_financials"]], ["002156.SZ", "688362.SH"])
            self.assertEqual(early["without_evidence"], ["688008.SH"])
            self.assertEqual(late["without_financials"], [])
            self.assertEqual(late["ranked"][0]["symbol"], "002156.SZ")
            self.assertEqual(late["ranked"][0]["statement"]["values"]["revenue"]["amount_cny"], "16041019909.75")
            self.assertTrue((await session.call_tool("historical_peer_financial_review", {**arguments, "as_of": "2026-09-03"})).isError)
            optical = {**arguments, "business": "光模块", "candidates": ["300394.SZ"]}
            before = tool_value(await session.call_tool("historical_peer_financial_review", {**optical, "as_of": "2026-08-18"}))
            after = tool_value(await session.call_tool("historical_peer_financial_review", {**optical, "as_of": "2026-08-19"}))
            self.assertEqual(before["without_evidence"], ["300394.SZ"])
            card = after["ranked"][0]
            self.assertEqual((card["symbol"], card["evidence"]["available_at"], card["evidence"]["page"]),
                             ("300394.SZ", "2026-08-19", 12))
            self.assertEqual(card["statement"]["values"]["parent_net_profit"]["amount_cny"], "1204285104.14")
        await self.exercise("2026-09-02", check)

    async def test_past_cutoff_is_applied_to_all_current_snapshots(self):
        async def check(session):
            overview = tool_value(await session.call_tool("overview", {}))
            self.assertEqual(overview["as_of"], "2026-02-12")
            result = tool_value(await session.call_tool("related_stocks", {"event_id": "event:glm5-release"}))
            self.assertFalse(result["found"])
            self.assertEqual(result["stocks"], [])
            result = tool_value(await session.call_tool("company_financials", {"symbol": "09988.HK"}))
            self.assertEqual(result, {"as_of": "2026-02-12", "found": False, "reports": []})
        await self.exercise("2026-02-12", check)

    async def test_synthetic_ingest_refreshes_same_mcp_process(self):
        temp, data = make_synthetic_data()
        self.addCleanup(temp.cleanup)
        document, extraction = new_extraction()
        store = GraphStore(data, persist=True)
        aligned = store.align_extraction(extraction, document)
        self.assertTrue(aligned["validation"]["valid"])

        async def check(session):
            initial = tool_value(await session.call_tool("related_stocks", {"event_id": "event:base"}))
            self.assertTrue(initial["found"])
            self.assertEqual(initial["stocks"], [])

            first = store.ingest({**aligned, "document": document})
            self.assertEqual(first["added_nodes"], 3)
            self.assertEqual(first["added_edges"], 3)
            await asyncio.sleep(0.03)
            refreshed = tool_value(await session.call_tool("related_stocks", {"event_id": "event:base"}))
            self.assertEqual([stock["symbol"] for stock in refreshed["stocks"]], ["NEW.SH"])
            source = tool_value(await session.call_tool("read_source", {"source_id": "src:new"}))
            self.assertTrue(source["found"])
            self.assertEqual(source["published_at"], "")
            self.assertEqual(source["date_status"], "captured_only")
            self.assertEqual(source["available_at"], "2024-02-02")

            second = store.ingest({**aligned, "document": document})
            self.assertEqual(second["added_nodes"], 0)
            self.assertEqual(second["added_edges"], 0)
            again = tool_value(await session.call_tool("related_stocks", {"event_id": "event:base"}))
            self.assertEqual([stock["symbol"] for stock in again["stocks"]], ["NEW.SH"])

        await self.exercise("2024-06-01", check, data)

    async def test_synthetic_future_relation_stays_hidden(self):
        temp, data = make_synthetic_data()
        self.addCleanup(temp.cleanup)
        document, extraction = new_extraction()
        store = GraphStore(data, persist=True)
        aligned = store.align_extraction(extraction, document)

        async def check(session):
            initial = tool_value(await session.call_tool("related_stocks", {"event_id": "event:base"}))
            self.assertEqual(initial["stocks"], [])
            store.ingest({**aligned, "document": document})
            await asyncio.sleep(0.03)
            after = tool_value(await session.call_tool("related_stocks", {"event_id": "event:base"}))
            self.assertEqual(after["stocks"], [])
            source = tool_value(await session.call_tool("read_source", {"source_id": "src:new"}))
            self.assertFalse(source["found"])
        await self.exercise("2024-01-15", check, data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
