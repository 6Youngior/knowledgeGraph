"""Check original statement evidence and compare it with the report's key figures."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import re
from unicodedata import normalize

from filing_archive import normalized
from filing_financials import FILE, filing_financials
from final_benchmark import archive
from final_graph import GraphHistory
from final_graph_extract import ROOT, checked_pages


SUMMARY_FIELDS = {"营业收入": "revenue", "归属于上市公司股东的净利润": "parent_net_profit",
                  "经营活动产生的现金流量净额": "operating_cash_flow", "总资产": "total_assets"}
SUMMARY_TITLE = re.compile(r"^(?:[一二三四五六七八九十]+[、.]|\([一二三四五六七八九十]+\)|\d+[.、])?"
                           r"主要会计数据(?:[和及]财务指标)?$")
AMOUNT = re.compile(r"^-?\d[\d,]*(?:\.\d+)?$")
PAGE_UNIT = re.compile(r"单位:(百万元|万元|千元|元)(?:币种:人民币)?$")
ROW_UNIT = re.compile(r"^(.*?)\((百万元|万元|千元|元)\)$")
SCALES = {"元": 1, "千元": 1000, "万元": 10000, "百万元": 1000000}


def key_figures(pages):
    """Read one-line amounts with an explicit unit in the early key-figures section."""
    lines = [(page, normalize("NFKC", line.strip())) for page, text in pages[:24]
             for line in text.splitlines() if line.strip()]
    for index, (start, row) in enumerate(lines):
        if not SUMMARY_TITLE.fullmatch(normalized(row)):
            continue
        figures, page_unit = {}, None
        for page, line in lines[index + 1:index + 58]:
            if page > start + 1 or "分季度" in line:
                break
            unit_line = PAGE_UNIT.search(normalized(line))
            if unit_line is not None:
                page_unit = unit_line[1]
            label, *cells = re.split(r"[ \t]{2,}|\t", line)
            label = normalized(label)
            own_unit = ROW_UNIT.fullmatch(label)
            field = SUMMARY_FIELDS.get(own_unit[1] if own_unit else label)
            unit = own_unit[2] if own_unit else page_unit
            if field and field not in figures and unit and len(cells) >= 2 and all(AMOUNT.fullmatch(cell) for cell in cells[:2]):
                amount = Decimal(cells[0].replace(",", ""))
                rounding = Decimal(SCALES[unit]).scaleb(amount.as_tuple().exponent) / 2
                figures[field] = (page, amount * SCALES[unit], rounding)
        if figures:
            return figures
    return {}


def audit(corpus, graph_path, data_dir):
    graph = GraphHistory.from_file(graph_path)
    sources = archive(corpus, graph.companies)
    findings = json.loads((data_dir / FILE).read_bytes())
    reports = findings["reports"]
    audited = 0
    comparisons = Counter()
    latest = max(report["available_at"] for report in reports)
    for report in reports:
        sid = report["source_id"]
        folder, original = sources[sid]
        pages = checked_pages(folder, original)
        by_page = {page: normalized(raw) for page, raw in pages}
        for field in ("symbol", "title", "published_at", "available_at", "pdf_sha256", "text_sha256"):
            if report[field] != original[field]:
                raise ValueError(f"财报索引与原档案不符：{sid} {field}")
        for statement in report["statements"].values():
            for kind in ("column", "unit"):
                if normalized(statement[f"{kind}_quote"]) not in by_page[statement[f"{kind}_page"]]:
                    raise ValueError(f"报表表头无法在原页核对：{sid} {kind}")
        for field, value in report["values"].items():
            if normalized(value["quote"]) not in by_page[value["page"]]:
                raise ValueError(f"财务原表行无法在原页核对：{sid} {field}")
            audited += 1
        for field, (page, value, tolerance) in key_figures(pages).items():
            observation = report["values"].get(field)
            if observation is None:
                continue
            if abs(value - Decimal(observation["amount_cny"])) > tolerance:
                raise ValueError(f"合并报表与摘要金额不符：{sid} {field} 第 {page} 页")
            comparisons[field] += 1
        prior = (date.fromisoformat(report["available_at"]) - timedelta(days=1)).isoformat()
        visible = filing_financials(data_dir, report["symbol"], prior, 8, latest=latest)["reports"]
        if any(item["source_id"] == sid for item in visible):
            raise ValueError(f"财报在披露之前可见：{sid}")
    if audited != findings["stats"]["observations"]:
        raise ValueError("财务观察数与发布统计不符")
    return {"audited_rows": audited, "key_figure_comparisons": sum(comparisons.values()),
            "by_metric": dict(sorted(comparisons.items())), "future_filings_hidden": len(reports)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT / ".fingraph/corpus")
    parser.add_argument("--graph", type=Path, default=ROOT / "data/final_graph/research_graph.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    print(json.dumps(audit(args.corpus, args.graph, args.data_dir), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
