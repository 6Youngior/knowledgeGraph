"""Exercise real read-only stdio tools on the course snapshot; never contact an LLM."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parents[2]
TARGET = "300308.SZ"
SUPPLIER = "300620.SZ"
LATEST = "2026-12-11"


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


@asynccontextmanager
async def snapshot(day):
    """Each date gets its own process; no context is copied into a rewind."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", str(ROOT / "code/mcp_server.py"), "--as-of", day,
              "--data-dir", str(ROOT / "data")],
        env={"FINGRAPH_OFFLINE": "1", "FINGRAPH_WEB_RPC": "1", "FINGRAPH_PINNED_AS_OF": "1",
             "FINGRAPH_AS_OF": day, "FINGRAPH_WEB_SEARCH": "off"},
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def call(tool, **arguments):
            response = await session.call_tool(tool, {"as_of": day, **arguments})
            check(not response.isError,
                  f"{day} / {tool}: MCP 调用失败，检查代码、依赖和数据版本。")
            data = response.structuredContent
            # FastMCP puts plain dicts in a JSON text block, Pydantic models in both forms.
            if data is None and len(response.content) == 1 and response.content[0].type == "text":
                data = json.loads(response.content[0].text)
            check(isinstance(data, dict) and data.get("as_of") == day, f"{day} / {tool}: 研究日不一致。")
            return data

        yield call


async def supply(call, visible):
    chain = await call("industry_chain", symbol=TARGET, depth=1, since="2026-01-01",
                       include_low_confidence=False)
    rows = chain["direct"]
    check(all(r["day"] <= chain["as_of"] and r["confidence"] == "standard" for r in rows),
          "披露日或置信度筛选失效。")
    matches = [r for r in rows if r["source"] == SUPPLIER and r["target"] == TARGET
               and r["type"] == "SUPPLIES"]
    check(bool(matches) == visible, "光库科技 → 中际旭创的可见性异常。")
    if visible:
        check(any(r["day"] == "2026-08-18" and r["page"] == 19 and "1225477531" in r["url"]
                  and "中际旭创" in r["quote"] for r in matches), "未定位到原报告第 19 页。")
    else:
        check("1225477531" not in json.dumps(chain), "提前返回了报告地址。")
    return {"as_of": chain["as_of"], "supplier_hits": len(matches)}


async def disclosure(call, visible, require_pdf):
    progress = await call("search_industry_evidence", query="300502.SZ", relation="大规模放量")
    check(progress["status"] == ("matched" if visible else "not_found"),
          "新易盛 1.6T 进度未按可用日筛选。")
    if visible:
        row = progress["rows"][0]
        check(row["target"] == "1.6T 光模块" and row["available_at"] == "2026-11-19"
              and row["page"] == 1 and "1225678180" in row["url"], "产品、文件或页码不符。")
        detail = await call("read_industry_evidence", evidence_id=row["evidence_id"])
        check(detail["rows"] == [row], "证据编号回查与搜索结果不符。")
    result = {"as_of": progress["as_of"], "progress": progress["status"]}
    if require_pdf:
        pages = await call("search_disclosure_pages", symbol="300502.SZ",
                           query="回购 股数 成交总金额", document="1225678180.PDF")
        check(pages["status"] != "archive_unavailable", "请按文档建立四份公告的本地全文索引。")
        if visible:
            check(any(r["page"] == 2 and "4,216,253" in r["quote"]
                      and "799,863,809.47" in r["quote"] for r in pages["rows"]),
                  "公告原文未检出实际股数和成交金额。")
        else:
            check(pages["status"] == "no_visible_documents" and not pages["rows"],
                  "提前读到了公告正文。")
        result["full_text"] = pages["status"]
    return result


async def run(require_pdf):
    report = {"scope": "stdio MCP only; no Pi or LLM", "supply_chain": [], "disclosures": [],
              "full_text_requested": require_pdf}
    for day in (LATEST, "2026-08-17"):
        async with snapshot(day) as call:
            report["supply_chain"].append(await supply(call, day == LATEST))
    for day in ("2026-11-19", "2026-11-18"):
        async with snapshot(day) as call:
            report["disclosures"].append(await disclosure(call, day == "2026-11-19", require_pdf))
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-pdf", action="store_true", help="require the local disclosure page index")
    asyncio.run(run(parser.parse_args().with_pdf))
