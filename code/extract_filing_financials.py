"""Build financial observations from verified, dated company filings."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from filing_financials import FILE, SCHEMA_VERSION, STATEMENTS
from final_benchmark import archive
from final_graph import GraphHistory
from final_graph_extract import ROOT, checked_pages, compact


REPORT_PERIOD = re.compile(r"(20\d{2})年(半年度|年度)报告")
TABLE_NAME = re.compile(r"^(?:\d+[、.])?(合并|母公司|公司)(资产负债表|利润表|现金流量表|"
                        r"(?:股东|所有者)权益变动表)(?:\(续\))?$")
NOTES_TITLE = re.compile(r"^(?:[一二三四五六七八九十]+[、.]|\d+[、.])?(?:合并)?财务报表附注$")
UNIT = re.compile(r"(?:单位:(?:人民币)?(百万元|万元|千元|元)(?=币种:|$)|人民币(百万元|万元|千元|元)$)")
OTHER_CURRENCY = re.compile(r"币种[:：](?!人民币)|(?:美元|港元|港币|欧元)(?:千元|万元|元)?$")
UNIT_SCALE = {"元": 1, "千元": 1000, "万元": 10000, "百万元": 1000000}
HEADING_PREFIX = re.compile(r"^(?:项目|资产|附注)")
FLOW_COLUMNS = re.compile(r"本(?:年|期)(?:发生额|金额|数)?(?:上年同期|上年|上期)(?:发生额|金额|数)?$")
BALANCE_COLUMNS = re.compile(r"期末(?:余额|数)?(?:期初|上年(?:年)?末)(?:余额|数)?$")
AMOUNT = r"(?:[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)"
AMOUNT_PAIR = re.compile(rf"^(?:(.+?)\s+)?({AMOUNT}|\({AMOUNT}\))\s+({AMOUNT}|\({AMOUNT}\))([^0-9.,]*?)$")
NOTE_COLUMN = re.compile(r"(?:附注)?[一二三四五六七八九十\d、.()\-]+$")
ROW_PREFIX = re.compile(r"^(?:[一二三四五六七八九十\d]+[、.]|\([一二三四五六七八九十\d]+\)|(?:其中|加|减):)")
ROW_QUALIFIER = re.compile(r"\((?:亏损|净亏损)[^)]*号填列\)$")
FIELDS = {
    "income": {
        "营业收入": "revenue", "营业成本": "operating_cost", "研发费用": "research_expense",
        "营业利润": "operating_profit", "归属于母公司股东的净利润": "parent_net_profit",
        "归属于母公司所有者的净利润": "parent_net_profit",
    },
    "balance": {"资产总计": "total_assets", "负债合计": "total_liabilities"},
    "cashflow": {"经营活动产生的现金流量净额": "operating_cash_flow"},
}


def columns_match(line, statement, period_end):
    if not HEADING_PREFIX.match(line):
        return False
    year = period_end.year
    if statement == "balance":
        if BALANCE_COLUMNS.search(line):
            return True
        dates = [tuple(map(int, parts)) for parts in re.findall(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", line)]
        current = (year, period_end.month, period_end.day)
        return len(dates) == 2 and dates[0] == current and dates[1] in {(year - 1, 12, 31), (year, 1, 1)}
    if FLOW_COLUMNS.search(line):
        return True
    if period_end.month == 6:
        period = r"年(?:半年度|1[-—–至]6月)"
    else:
        period = r"年(?:度|1[-—–至]12月)"
    return bool(re.search(rf"{year}{period}{year - 1}{period}$", line))


def cny(raw, scale):
    value = raw.replace(",", "").replace("−", "-")
    if value.startswith("("):
        value = "-" + value[1:-1].lstrip("-")
    return f"{Decimal(value) * scale:.2f}"


def financial_row(line, before, after, labels, scale):
    amounts = AMOUNT_PAIR.fullmatch(unicodedata.normalize("NFKC", line))
    if amounts is None:
        return None
    prefix, current, comparator, tail = amounts.groups()
    parts = re.split(r"\s{2,}|\t", prefix or "", maxsplit=1)
    if len(parts) == 2 and not NOTE_COLUMN.fullmatch(compact(parts[1])):
        return None
    # A bare, short integer can be a note number followed by a single amount.
    if len(parts) == 1 and re.fullmatch(r"\d{1,3}", current):
        return None
    # The PDF sometimes emits the label above or around the two numeric columns.
    label_text = parts[0] + tail
    joins = [(label_text, line)] if prefix else []
    if prefix and after:
        joins.append((label_text + after, line + "\n" + after))
    if before:
        joins.append((before + label_text, before + "\n" + line))
        if after:
            joins.append((before + label_text + after, before + "\n" + line + "\n" + after))
    for candidate, excerpt in joins:
        label = ROW_QUALIFIER.sub("", ROW_PREFIX.sub("", compact(candidate)))
        if label in labels:
            return labels[label], cny(current, scale), cny(comparator, scale), excerpt
    return None


def statement_facts(pages, period_end):
    lines = [(page, line.strip(), compact(line)) for page, content in pages for line in content.splitlines() if line.strip()]
    headings = {name[2:]: key for key, name in STATEMENTS.items()}
    statements, values = {}, {}
    for at, (start_page, _, text) in enumerate(lines):
        title = TABLE_NAME.fullmatch(text)
        if title is None or title[1] != "合并":
            continue
        statement = headings.get(title[2])
        if statement is None or statement in statements:
            continue
        unit, source = None, None
        rows, ambiguous = {}, set()
        for offset in range(at + 1, len(lines)):
            page, line, packed = lines[offset]
            if page > start_page + 5 or NOTES_TITLE.fullmatch(packed):
                break
            next_title = TABLE_NAME.fullmatch(packed)
            if next_title is not None:
                if next_title.groups() != title.groups():
                    break
                continue
            if source is None:
                if offset - at > 24 or OTHER_CURRENCY.search(packed):
                    break
                found = UNIT.search(packed)
                if found is not None:
                    unit = (found[1] or found[2], page, line)
                if unit is not None and columns_match(packed, statement, period_end):
                    source = {"unit": unit[0], "unit_page": unit[1], "unit_quote": unit[2],
                              "column_page": page, "column_quote": line}
                continue
            before = lines[offset - 1][1] if lines[offset - 1][0] == page else ""
            after = lines[offset + 1][1] if offset + 1 < len(lines) and lines[offset + 1][0] == page else ""
            parsed = financial_row(line, before, after, FIELDS[statement], UNIT_SCALE[source["unit"]])
            if parsed is not None:
                metric, current, comparator, quote = parsed
                old = rows.get(metric)
                if old is not None and (old["amount_cny"], old["comparator_cny"]) != (current, comparator):
                    ambiguous.add(metric)
                elif old is None:
                    rows[metric] = {"amount_cny": current, "comparator_cny": comparator, "page": page, "quote": quote}
        for metric in ambiguous:
            del rows[metric]
        if rows:
            statements[statement] = source
            values.update(rows)
    return statements, values


def build(corpus: Path, graph_path: Path):
    graph = GraphHistory.from_file(graph_path)
    published = archive(corpus, graph.companies)
    reports = []
    for source_id, (folder, raw) in sorted(published.items(), key=lambda pair: (pair[1][1]["available_at"], pair[0])):
        match = REPORT_PERIOD.search(compact(raw["title"]))
        if match is None:
            continue
        half_year = match[2] == "半年度"
        end = date(int(match[1]), 6, 30) if half_year else date(int(match[1]), 12, 31)
        if not end.isoformat() < raw["published_at"][:10] <= raw["available_at"]:
            raise ValueError(f"财务报告期与披露日期不一致：{source_id}")
        statements, values = statement_facts(checked_pages(folder, raw), end)
        if not values:
            continue
        reports.append({"source_id": source_id, "symbol": raw["symbol"], "title": raw["title"],
                        "period_end": end.isoformat(), "period_type": "half_year" if half_year else "annual",
                        "published_at": raw["published_at"], "available_at": raw["available_at"],
                        "url": raw["url"].split("#", 1)[0], "pdf_sha256": raw["pdf_sha256"],
                        "text_sha256": raw["text_sha256"], "statements": statements, "values": values})
    return {"schema_version": SCHEMA_VERSION, "reports": reports, "stats": {
        "input_reports": len(published), "reports_with_values": len(reports),
        "companies": len({report["symbol"] for report in reports}),
        "observations": sum(len(report["values"]) for report in reports),
        "by_metric": dict(sorted(Counter(key for report in reports for key in report["values"]).items())),
        "by_period_type": dict(sorted(Counter(report["period_type"] for report in reports).items())),
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT / ".fingraph/corpus")
    parser.add_argument("--graph", type=Path, default=ROOT / "data/final_graph/research_graph.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / FILE)
    args = parser.parse_args()
    payload = build(args.corpus, args.graph)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(payload["stats"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
