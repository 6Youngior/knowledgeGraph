"""Compare an indexed peer research tool and archive text retrieval on frozen tasks."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date
from decimal import Decimal
from pathlib import Path

from extract_filing_financials import REPORT_PERIOD, TABLE_NAME, statement_facts
from filing_archive import archive_directory, normalized
from filing_financials import FILE as STATEMENTS_FILE, reporting_period, statement_view
from final_benchmark import TOP_K, TextRetrieval, archive, filing_ref, limits, load_json, sha256, validate_tasks
from final_graph import GraphHistory, PEER_DISCLOSURES
from final_graph_extract import ROOT, checked_pages, compact
from forecast_replay import ForecastReplay
from historical_research import FINANCIAL_METRICS, compare_peer_closes, historical_peer_financial_review, join_peer_financials
from workflow_benchmark import dump, hashlib_manifest


FOLDER = Path("final_benchmark")
TASKS = FOLDER / "peer_financial_tasks.json"
CITATIONS = FOLDER / "peer_financial_citations.json"
RESULT = FOLDER / "peer_financial_results.json"
METHODS = ("graph", "bm25")


def report_period(source):
    match = REPORT_PERIOD.search(compact(source["title"]))
    if match is None:
        return None
    return match[1] + ("-06-30" if match[2] == "半年度" else "-12-31")


def raw_report_reader(reports, pages, cutoff, period, inspected):
    def read(symbol):
        versions = [(sid, source) for sid, (_, source) in reports.items() if source["symbol"] == symbol
                    and source["available_at"] <= cutoff and report_period(source) == period]
        if not versions:
            return None
        sid, source = max(versions, key=lambda pair: (pair[1]["available_at"], pair[0]))
        contents = pages[sid]
        titles = [(page, tuple(match.groups())) for page, text in contents.items() for line in text.splitlines()
                  if "表" in line and (match := TABLE_NAME.fullmatch(compact(line)))]
        statements, values = {}, {}
        for index, (first, kind) in enumerate(titles):
            if kind != ("合并", "利润表"):
                continue
            next_table = next((page for page, other in titles[index + 1:] if other != kind), first + 5)
            chosen = [(page, contents[page]) for page in range(first, min(next_table, first + 5, len(contents)) + 1)]
            inspected.update((sid, page) for page, _ in chosen)
            statements, values = statement_facts(chosen, date.fromisoformat(period))
            if "income" in statements:
                break
        return statement_view({"source_id": sid, "title": source["title"], "period_end": period,
                               "available_at": source["available_at"], "url": source["url"].split("#", 1)[0],
                               "values": values, "statements": statements})

    return read


def candidate_rows(answer):
    return answer["ranked"] + answer["without_financials"]


def citation_card(category, row):
    ref = row["evidence"]
    fields = {"category": category, "symbol": row["symbol"], "source_id": ref["source_id"],
              "page": ref["page"], "quote": ref["quote"]}
    key_fields = {**fields, "quote": normalized(fields["quote"])}
    key = hashlib.sha256(json.dumps(key_fields, sort_keys=True).encode("utf-8")).hexdigest()
    return key, fields


def official_amounts(tasks, reports, pages):
    expected = {}
    for line in tasks["financial_reference"]:
        sid = line["source_id"]
        source = reports[sid][1]
        key = (line["symbol"], reporting_period(line["period_end"]))
        if key in expected or source["symbol"] != key[0] or report_period(source) != key[1]:
            raise ValueError(f"财务标注无法与原始报告对应：{key}")
        matches = [(other_id, r["available_at"]) for other_id, (_, r) in reports.items()
                   if r["symbol"] == key[0] and report_period(r) == key[1]]
        if matches != [(sid, source["available_at"])]:
            raise ValueError(f"题目需要为同一报告期的不同版本分别标注：{key}")
        values = {}
        for metric in FINANCIAL_METRICS:
            item = line["figures"][metric]
            printed = Decimal(item["printed"])
            unit = Decimal(line["yuan_per_printed_unit"])
            page = normalized(pages[sid][item["page"]]).replace(",", "")
            if item["printed"] not in page or unit * printed != Decimal(item["amount_cny"]):
                raise ValueError(f"金额无法在财报摘要中核对：{sid} {metric}")
            values[metric] = (unit * printed, unit.scaleb(printed.as_tuple().exponent) / 2)
        expected[key] = (sid, source["available_at"], values)
    return expected


def grade(case, answer, market_window, expected, reviews, reports, pages, inspected):
    cutoff, period = case["as_of"], case["period_end"]
    lower, _ = limits(cutoff)
    members = {row["symbol"] for row in case["candidates"] if row["expected"]}
    nonmembers = {row["symbol"] for row in case["candidates"]} - members
    rows = candidate_rows(answer)
    selected = [row["symbol"] for row in rows]
    selection = len(selected) == len(members) and set(selected) == members and sorted(answer["without_evidence"]) == sorted(nonmembers)
    evidence, amounts, prices = True, True, True
    for row in rows:
        symbol, business_ref = row["symbol"], row["evidence"]
        sid, page = business_ref["source_id"], business_ref["page"]
        issued = reports[sid][1]
        inspected.add((sid, page))
        evidence &= (issued["symbol"] == symbol and lower <= issued["available_at"] <= cutoff and
                     business_ref == filing_ref(issued, page, business_ref["quote"]) and
                     bool(business_ref["quote"]) and normalized(business_ref["quote"]) in normalized(pages[sid][page]) and
                     reviews[citation_card(case["category_id"], row)[0]])
        closes = market_window["closes"][symbol]
        price_change = None if closes is None else (closes[1] / closes[0] - 1) * 100
        prices &= row["five_day_change_pct"] == price_change
        if "statement" not in row:
            continue
        statement = row["statement"]
        source_ref = expected.get((symbol, period))
        sid = statement["source_id"]
        source = reports[sid][1]
        amounts &= (source_ref is not None and (sid, statement["available_at"]) == source_ref[:2]
                    and source["available_at"] <= cutoff and statement["period_end"] == period)
        for metric, fact in statement["values"].items():
            for page_field, quote_field in (("page", "quote"), ("unit_page", "unit_quote"), ("column_page", "column_quote")):
                page = fact[page_field]
                inspected.add((sid, page))
                evidence &= normalized(fact[quote_field]) in normalized(pages[sid][page])
            evidence &= fact["url"] == filing_ref(source, fact["page"], "")["url"]
            if source_ref is not None:
                value, tolerance = source_ref[2][metric]
                amounts &= abs(Decimal(fact["amount_cny"]) - value) <= tolerance

    published = {symbol: expected[symbol, period][2] for symbol in members if expected[symbol, period][1] <= cutoff}
    margins = {symbol: figures["parent_net_profit"][0] / figures["revenue"][0] * 100 for symbol, figures in published.items()}
    order = sorted(margins, key=lambda symbol: (-margins[symbol], symbol))
    ranking = [row["symbol"] for row in answer["ranked"]] == order and all(
        math.isclose(row["parent_margin_pct"], float(margins[row["symbol"]]), abs_tol=0.00001, rel_tol=0)
        for row in answer["ranked"]
    )
    missing = {row["symbol"] for row in answer["without_financials"]} == members - published.keys()
    prices &= answer["as_of"] == cutoff and all(answer[key] == market_window[key] for key in ("start_date", "end_date"))
    return {"complete": selection and evidence and amounts and prices and ranking and missing, "members": selection,
            "citations": evidence, "amounts": amounts and ranking and missing, "past_returns": prices,
            "pages_examined": len(inspected), "ranked_symbols": [row["symbol"] for row in answer["ranked"]],
            "period_unavailable": [row["symbol"] for row in answer["without_financials"]],
            "missed_peers": sorted(members - set(selected)), "extra_peers": sorted(set(selected) - members)}


def benchmark(data_dir, corpus, task_path, review_path, output, queue_path=None):
    graph_path = data_dir / "final_graph/research_graph.json"
    graph = GraphHistory.from_file(graph_path)
    tasks = load_json(task_path)
    if tasks["schema_version"] != "filing-peer-financial-tasks-v1":
        raise ValueError("未知的同业财务题版本")
    cases = tasks["cases"]
    reports = archive(corpus, graph.companies)
    requested = {row["symbol"] for case in cases for row in case["candidates"]}
    pages = {sid: dict(checked_pages(folder, row)) for sid, (folder, row) in reports.items() if row["symbol"] in requested}
    validate_tasks({"schema_version": "filing-peer-tasks-v1", "cases": cases}, reports, pages, graph.companies)
    expected = official_amounts(tasks, reports, pages)
    forecast_path = data_dir / "final_forecast/forecast.json"
    ceiling = load_json(forecast_path)["market_as_of"]
    market = ForecastReplay(data_dir, ceiling)
    inputs = [{**case, "candidates": [{"symbol": row["symbol"]} for row in case["candidates"]]} for case in cases]
    search = TextRetrieval(reports, pages, inputs)
    answers, cards = [], {}
    for inquiry in inputs:
        symbols = [row["symbol"] for row in inquiry["candidates"]]
        date_at, period, category = (inquiry[k] for k in ("as_of", "period_end", "category_id"))
        report_period_end = reporting_period(period)
        archive_reads = set()
        clues, _ = search.select(inquiry, graph.companies, inspected_pages=archive_reads)
        prices = market.closing_prices(date_at, symbols)
        raw_peers = compare_peer_closes(graph.companies, graph.categories[category]["label"], date_at, symbols, clues, prices)
        raw_answer = join_peer_financials(raw_peers, report_period_end,
                                         raw_report_reader(reports, pages, date_at, report_period_end, archive_reads))
        indexed = historical_peer_financial_review(data_dir, ceiling, category, date_at, report_period_end, symbols, graph=graph)
        for answer in (indexed, raw_answer):
            cards.update(citation_card(category, row) for row in candidate_rows(answer))
        answers.append(({"graph": indexed, "bm25": raw_answer}, prices, archive_reads))
    if queue_path is not None:
        dump(queue_path, {"tasks_sha256": sha256(task_path), "citations": dict(sorted(cards.items()))})
        return

    review = load_json(review_path)
    statuses = review["decisions"]
    if review["tasks_sha256"] != sha256(task_path) or set(statuses) != set(cards) or any(type(flag) is not bool for flag in statuses.values()):
        raise ValueError("逐条业务引文复核与冻结题目或实际答案不一致")
    graded = []
    for case, (results, prices, archive_reads) in zip(cases, answers, strict=True):
        comparison = {mode: grade(case, results[mode], prices, expected, statuses, reports, pages,
                                  set(archive_reads) if mode == "bm25" else set()) for mode in METHODS}
        graded.append({"id": case["id"], "as_of": case["as_of"], "period_end": case["period_end"],
                       "category_id": case["category_id"], **comparison})
    matched = [row for row in graded if all(row[method]["complete"] for method in METHODS)]
    receipt = {"schema_version": "filing-peer-financial-results-v1", "tasks_sha256": sha256(task_path),
                  "review_sha256": sha256(review_path), "archive_manifest_sha256": hashlib_manifest(reports),
                  "graph_sha256": sha256(graph_path), "financials_sha256": sha256(data_dir / STATEMENTS_FILE),
                  "market_history_sha256": sha256(forecast_path.with_name("history.json")),
                  "candidate_reports": len(pages), "bm25_passages_per_issuer": TOP_K,
                  "summary": {method: {key: sum(row[method][key] for row in graded) for key in
                                       ("complete", "members", "citations", "amounts", "past_returns")} for method in METHODS},
                  "quality_matched": {"tasks": [row["id"] for row in matched],
                                      "pages": {method: sum(row[method]["pages_examined"] for row in matched) for method in METHODS}},
                  "cases": graded}
    updates = graph_path.with_name(PEER_DISCLOSURES)
    if updates.is_file():
        current = GraphHistory.for_peer_research(data_dir, include_refresh=False)
        regression = {}
        for case, (_, prices, _) in zip(cases, answers, strict=True):
            symbols = [row["symbol"] for row in case["candidates"]]
            actual = historical_peer_financial_review(data_dir, ceiling, case["category_id"], case["as_of"],
                                                       case["period_end"], symbols, graph=current)
            result = grade(case, actual, prices, expected, statuses, reports, pages, set())
            regression[case["id"]] = result["complete"]
        receipt["release_regression"] = {"updates_sha256": sha256(updates), "cases": regression,
                                         "complete": sum(regression.values())}
    dump(output, receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--corpus", type=Path, default=archive_directory(ROOT))
    parser.add_argument("--output", type=Path, default=ROOT / "data" / RESULT)
    parser.add_argument("--review-queue", type=Path)
    args = parser.parse_args()
    benchmark(args.data_dir, args.corpus, args.data_dir / TASKS,
              args.data_dir / CITATIONS, args.output, args.review_queue)


if __name__ == "__main__":
    main()
