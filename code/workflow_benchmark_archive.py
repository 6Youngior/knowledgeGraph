"""Restricted, read-only access to a single benchmark cutoff's filing pages."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from filing_archive import FilingArchive
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False, idempotentHint=True)


def serve(payload: dict) -> None:
    filings = FilingArchive(payload["reports"])
    archive = FastMCP("benchmark_filings")
    archive.add_tool(filings.list_filings, annotations=READ_ONLY)
    archive.add_tool(filings.search_filings, annotations=READ_ONLY)
    archive.add_tool(filings.read_filing_page, annotations=READ_ONLY)
    archive.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    options = parser.parse_args()
    serve(json.loads(options.archive.read_bytes()))
