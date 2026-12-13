"""Run the dated FinGraph example over MCP stdio, or print a client config."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path


SERVER = Path(__file__).resolve().parents[2] / "code" / "mcp_server.py"


def settings(day: str) -> dict:
    return {
        "command": sys.executable,
        "args": ["-X", "utf8", str(SERVER), "--as-of", day],
        "env": {"FINGRAPH_OFFLINE": "1"},
    }


async def show(day: str) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(**settings(day))
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def call(tool: str, **arguments) -> dict:
            response = await session.call_tool(tool, {"as_of": day, **arguments})
            if response.isError:
                raise RuntimeError(response.content[0].text)
            return response.structuredContent

        print(f"中际旭创 · 300308.SZ · 研究日 {day}")
        for role in ("量产出货", "取得订单"):
            result = await call("search_industry_evidence", query="300308.SZ", relation=role)
            print(f"\n{role} · {result['status']} · {result['total']} 条")
            if result["status"] == "archive_unavailable":
                raise RuntimeError("缺少产业归档，请检查 data/ai_atlas。")
            for row in result["rows"]:
                detail = await call("read_industry_evidence", evidence_id=row["evidence_id"])
                if detail["rows"] != [row] or row["available_at"] > day:
                    raise RuntimeError("原文复核失败，或证据超出研究日。")
                print(f"{row['target']}：{row['quote']}")
                print(f"文件日期 {row['published_on']} · 可用日 {row['available_at']} · PDF 第 {row['page']} 页")
                print(row["url"])
                print(row["evidence_id"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", choices=("2026-04-24", "2026-04-25"), default="2026-04-25")
    parser.add_argument("--config", action="store_true", help="print mcpServers JSON instead of running the example")
    options = parser.parse_args()
    if options.config:
        print(json.dumps({"mcpServers": {"fingraph": settings(options.as_of)}}, ensure_ascii=False, indent=2))
    else:
        asyncio.run(show(options.as_of))
