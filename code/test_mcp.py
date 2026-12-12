"""Real SDK stdio calls: protocol, temporary refresh, schemas and cutoff.

The synthetic fixture has exact expected counts.  The real seed graph is used
only for structural/source checks, never as a fixed answer key.
"""
import asyncio
import json
import os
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
    async def exercise(self, as_of, callback, data_dir=None, **options):
        env = {"PYTHONUTF8": "1", "FINGRAPH_AS_OF": as_of, **options}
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

    async def test_web_search_requires_opt_in_unpinned_current_session(self):
        from public_search import now
        today = now().date().isoformat()

        async def check(session):
            tools = await session.list_tools()
            schema = next(t.inputSchema for t in tools.tools if t.name == "web_search")
            self.assertEqual(set(schema["required"]), {"query", "as_of"})
            for day, query, status in [("2020-01-01", "海光信息 最新 公告", "disabled"), (today, "private", "invalid")]:
                response = await session.call_tool("web_search", {"as_of": day, "query": query})
                self.assertFalse(response.isError)
                self.assertEqual(tool_value(response)["status"], status)

        async def absent(session):
            self.assertNotIn("web_search", {t.name for t in (await session.list_tools()).tools})

        await self.exercise(today, check, FINGRAPH_WEB_SEARCH="open-websearch")
        await self.exercise(today, absent, FINGRAPH_WEB_SEARCH="open-websearch", FINGRAPH_PINNED_AS_OF="1")
        await self.exercise(today, absent, FINGRAPH_WEB_SEARCH="open-websearch", FINGRAPH_OFFLINE="1")
        await self.exercise("2020-01-01", absent, FINGRAPH_WEB_SEARCH="open-websearch")
        await self.exercise(today, absent)

    async def test_optical_event_tool_reads_prior_session_only(self):
        async def check(session):
            result = await session.call_tool("optical_event_research",
                                             {"as_of": "2026-08-13", "event_id": "cohr-2026q4"})
            self.assertFalse(result.isError, result)
            packet = tool_value(result)
            self.assertEqual(packet["prior_session"], "2026-08-12")
            self.assertTrue(packet["companies"])
            self.assertNotIn("replay", packet)
            invalid = await session.call_tool("optical_event_research", {"as_of": "2026-08-14"})
            self.assertTrue(invalid.isError)
        await self.exercise("2026-08-13", check)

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

    async def test_industry_structured_query_and_same_web_lookup(self):
        from fastapi.testclient import TestClient
        from fastapi import FastAPI
        from research_chat import chat_router

        app = FastAPI()
        app.include_router(chat_router(ROOT / "data"))
        async def check(session):
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            tool = tools["search_industry_evidence"]
            self.assertTrue(tool.annotations.readOnlyHint)
            self.assertFalse(tool.annotations.openWorldHint)
            self.assertEqual(set(tool.inputSchema["required"]), {"query", "as_of"})
            self.assertIn("rows", tool.outputSchema["properties"])
            args = {"query": "ＤｅｅｐＳｅｅｋ－Ｒ１", "as_of": "2025-02-05"}
            found = await session.call_tool(tool.name, args)
            self.assertFalse(found.isError)
            payload = found.structuredContent
            self.assertEqual({(r["company"], r["relation"]) for r in payload["rows"]},
                             {("DeepSeek", "发布"), ("百度集团", "千帆上架")})
            later = next(r for r in payload["rows"] if r["company"] == "百度集团")
            self.assertIsNone(later["page"])
            with TestClient(app, base_url="http://127.0.0.1:8017", client=("127.0.0.1", 1234)) as client:
                response = client.post("/api/research/chat/inspect", json={"as_of": args["as_of"],
                                       "tool": "industry_evidence", "arguments": {"query": args["query"]}})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["data"], payload)
                self.assertEqual({e["evidence_id"] for e in response.json()["evidence"]},
                                 {e["evidence_id"] for e in payload["rows"]})
            read = lambda day: session.call_tool("read_industry_evidence", {
                "as_of": day, "evidence_id": later["evidence_id"]})
            self.assertEqual(tool_value(await read("2025-02-05"))["rows"], [later])
            self.assertEqual(tool_value(await read("2025-02-04"))["rows"], [])
            early = tool_value(await session.call_tool(tool.name, {**args, "as_of": "2025-01-19"}))
            self.assertEqual((early["status"], early["total"], early["rows"]), ("not_found", 0, []))
            self.assertTrue((await session.call_tool(tool.name, {**args, "as_of": "2025-02-06"})).isError)
        await self.exercise("2025-02-05", check)

    async def test_disclosure_search_stdio_web_agree_and_preserve_cutoff(self):
        import disclosure_search as ds
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from research_chat import chat_router

        data = ROOT / "data"
        app = FastAPI()
        app.include_router(chat_router(data))
        args = {"symbol": "300502.SZ", "query": "回购 股数 成交总金额",
                "document": "1225678180.PDF", "limit": 1}
        async def check(session):
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            tool = tools["search_disclosure_pages"]
            self.assertTrue(tool.annotations.readOnlyHint)
            self.assertFalse(tool.annotations.openWorldHint)
            self.assertEqual(set(tool.inputSchema["required"]), {"as_of", "symbol", "query"})
            indexed = (data / ds.INDEX).is_file()
            if os.environ.get("FINGRAPH_TEST_DISCLOSURE_PDFS"):
                self.assertTrue(indexed, "build project-local index before real-PDF validation")
            for date, expected in (("2026-11-18", "no_visible_documents"), ("2026-11-19", "matched")):
                result = await session.call_tool(tool.name, {**args, "as_of": date})
                self.assertFalse(result.isError)
                self.assertEqual(result.structuredContent["status"], expected if indexed else "archive_unavailable")
                with TestClient(app, base_url="http://127.0.0.1:8017", client=("127.0.0.1", 1234)) as client:
                    web = client.post("/api/research/chat/inspect",
                                       json={"as_of": date, "tool": tool.name, "arguments": args})
                    self.assertEqual(web.status_code, 200, web.text)
                    self.assertEqual(web.json()["data"], result.structuredContent)
                    if indexed and expected == "matched":
                        self.assertEqual(web.json()["evidence"][0]["page"], 2)
                        self.assertIn("799,863,809.47", web.json()["evidence"][0]["quote"])
                    else:
                        self.assertEqual(web.json()["evidence"], [])
                        self.assertTrue(web.json()["warnings"])
            self.assertTrue((await session.call_tool(tool.name, {**args, "as_of": "2026-11-20"})).isError)
        await self.exercise("2026-11-19", check)

    async def test_current_seed_graph_structure_and_sources(self):
        async def check(session):
            tools = await session.list_tools()
            self.assertEqual({t.name for t in tools.tools}, {
                "overview", "search_entities", "related_stocks", "read_source",
                "search_industry_evidence", "read_industry_evidence", "search_disclosure_pages",
                "price_history", "company_financials", "entity_relations", "quant_research",
                "screen_stocks", "analyze_portfolio", "five_day_forecast", "historical_peer_review",
                "search_historical_filings", "read_historical_filing", "historical_filing_financials",
                "historical_peer_financial_review",
                "historical_market_context", "historical_business_context", "stock_outlook", "optical_event_research",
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

    async def test_scoped_prediction_uses_the_same_date_as_market_and_business_tools(self):
        day = "2026-08-24"
        symbols = ["天孚通信", "300502"]
        arguments = {"symbols": symbols, "as_of": day}

        async def check(session):
            prediction = tool_value(await session.call_tool("five_day_forecast", arguments))
            self.assertEqual(prediction["requested_symbols"], ["300394.SZ", "300502.SZ"])
            self.assertEqual({row["symbol"] for row in prediction["predictions"]}, set(prediction["requested_symbols"]))
            self.assertTrue(all(len(row["forecast_pct"]) == 5 for row in prediction["predictions"]))
            for row in prediction["predictions"]:
                self.assertEqual(row["with_graph_5d_pct"], row["forecast_pct"][-1])
                self.assertEqual(row["price_only_5d_pct"], row["price_volume_forecast_pct"][-1])
            self.assertGreater(prediction["universe_size"], 2)
            self.assertNotIn("outcome_available", prediction)

            market = tool_value(await session.call_tool("historical_market_context", arguments))
            self.assertEqual(market["price_as_of"], day)
            self.assertEqual(len(market["dates"]), 21)
            for row in market["stocks"]:
                self.assertAlmostEqual(row["return_5d_pct"], (row["close"][-1] / row["close"][-6] - 1) * 100, places=5)
            graph = tool_value(await session.call_tool("historical_business_context", arguments))
            self.assertTrue(graph["relationships"])
            self.assertTrue(all(row["evidence"]["available_at"] <= day for row in graph["relationships"]))
            self.assertEqual([prediction["as_of"], market["as_of"], graph["as_of"]], [day] * 3)
            outlook = tool_value(await session.call_tool("stock_outlook", arguments))
            self.assertEqual(outlook["past_five_start"], market["dates"][-6])
            self.assertEqual(outlook["business_evidence"], graph["relationships"])
            self.assertEqual(outlook["price_only_order"], prediction["price_only_order"])
            self.assertIn("过去五日 | 图谱同行和量价 | 仅量价", outlook["comparison"])
            self.assertIn("图谱同行和量价模型排首位的是天孚通信", outlook["assessment"])
            for tool in ("five_day_forecast", "historical_market_context", "historical_business_context", "stock_outlook"):
                later = await session.call_tool(tool, {**arguments, "as_of": "2026-08-25"})
                self.assertTrue(later.isError)

        await self.exercise(day, check)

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
