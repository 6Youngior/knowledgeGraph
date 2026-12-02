"""Compare the archived business graph against an as-of BM25 retrieval baseline."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from final_graph import EVIDENCE_DAYS, GraphHistory
from final_graph_categories import BUSINESSES
from final_graph_extract import ARCHIVE_TYPES, ROOT, TAXONOMY, checked_pages, compact, read_jsonl


TOP_K = 12
INTENT = ("主营业务", "主要业务", "主要产品", "产品体系", "提供", "销售", "交付", "收入", "出货", "从事", "推出", "服务")
SENTENCE_BREAK = re.compile(r"[^。．！？；;]+")
WORD = re.compile(r"[一-龥]|[A-Za-z0-9]+")
REVENUE_ROW = re.compile(r"(?P<label>\S.{0,50}?)\s{2,}(?P<current>[0-9][0-9,]*(?:\.[0-9]+)?)\s{2,}[-+\d]")
WRONG_ROLE = re.compile(r"外包给|由.{0,20}代工|委托.{0,20}生产|采购|供应商|竞争对手|正在研发|拟推出|尚未|"
                        r"应用于|用于|适用于|配套于|需求|面向.{0,16}市场|搭载|集成了|相比")
AFFIRMS = re.compile(r"主营业务(?:是|为|包括)|主要业务(?:是|为|包括)|业务(?:主要)?(?:涵盖|包括|为)|"
                     r"(?:主要)?从事|(?:主要)?产品(?:线|组合)?(?:主要)?(?:包括|涵盖|为)|"
                     r"(?:自主)?(?:生产|销售|提供|推出|发布|交付)|(?:已)?构建.{0,8}(?:覆盖|涵盖)")
WRONG_SUFFIX = re.compile(r"^(?:厂商|客户|市场|下游|投资|部件|的配套|配套产品|配套芯片|用芯片|芯片厂商)")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive(corpus, symbols):
    by_pdf = {}
    for manifest in sorted(corpus.glob("*/documents.jsonl")):
        for row in read_jsonl(manifest):
            if (row.get("symbol") in symbols and row.get("complete") and
                    row.get("version_status") in ARCHIVE_TYPES and urlsplit(row["url"]).scheme in {"http", "https"} and
                    urlsplit(row["url"]).hostname == "static.cninfo.com.cn"):
                by_pdf.setdefault(row["pdf_sha256"], (manifest.parent, row))
    return {report["id"]: (folder, report) for folder, report in by_pdf.values()}


def limits(cutoff):
    end = date.fromisoformat(cutoff)
    return (end - timedelta(days=EVIDENCE_DAYS)).isoformat(), end.isoformat()


def filing_ref(report, page, quote):
    return {"source_id": report["id"], "title": report["title"],
            "url": report["url"].split("#", 1)[0] + f"#page={page}",
            "published_at": report["published_at"], "available_at": report["available_at"],
            "page": page, "quote": quote}


def validate_tasks(payload, reports, pages, symbols):
    if payload.get("schema_version") != "filing-peer-tasks-v1":
        raise ValueError("未知的同行基准题版本")
    tasks = payload["cases"]
    checked = {}
    for task in tasks:
        start, end = limits(task["as_of"])
        if task["id"] in checked or task["category_id"] not in BUSINESSES:
            raise ValueError(f"重复题目或未知业务: {task['id']}")
        refs = {}
        for row in task["candidates"]:
            symbol = row["symbol"]
            if symbol not in symbols or symbol in refs or type(row["expected"]) is not bool:
                raise ValueError(f"候选公司不在股票池中、重复或标注无效: {task['id']} {symbol}")
            evidence = None
            if row.get("report"):
                sid = "src:filing-" + row["report"]
                report = reports[sid][1]
                if report["symbol"] != symbol or not start <= report["available_at"] <= end:
                    raise ValueError(f"标注引用超时或公司不符: {task['id']} {symbol}")
                page = row["page"]
                text = pages[sid][page]
                if not compact(row["anchor"]) or compact(row["anchor"]) not in compact(text):
                    raise ValueError(f"标注摘录与财报页不符: {task['id']} {symbol} p{page}")
                evidence = filing_ref(report, page, row["anchor"])
            elif row["expected"] or not row.get("reason"):
                raise ValueError(f"无证据标注需要理由: {task['id']} {symbol}")
            refs[symbol] = {"expected": row["expected"], "evidence": evidence, "reason": row.get("reason")}
        checked[task["id"]] = refs
    return checked


@dataclass(frozen=True)
class Passage:
    sid: str
    page: int
    quote: str
    length: int
    frequencies: tuple[int, ...]
    revenue_context: bool


def passages(text):
    """Use literal sentences and table rows; split long runs while retaining page coordinates."""
    emitted = set()
    for match in SENTENCE_BREAK.finditer(text):
        quote = text[match.start():match.end()].strip()
        if 10 <= len(quote) <= 340 and quote not in emitted:
            yield quote, False
            emitted.add(quote)
    context = compact(text)
    revenue_context = "营业收入" in context and "分产品" in context and "成本构成项目" not in context
    for line in text.splitlines():
        quote = line.strip()
        row = revenue_context and bool(REVENUE_ROW.match(quote))
        if 10 <= len(quote) <= 260 and (row or quote not in emitted):
            yield quote, row


def evidence_position(text, start, end):
    return WRONG_ROLE.search(text[start:end]) is None and WRONG_SUFFIX.search(text[end:]) is None


def supports_business(passage, name, category, text=None):
    phrase, table = TAXONOMY[category]
    if passage.revenue_context:
        row = REVENUE_ROW.match(passage.quote)
        if row and table.fullmatch(compact(row["label"])) and float(row["current"].replace(",", "")) > 0:
            return True
    text = compact(passage.quote) if text is None else text
    issuer = re.compile(rf"(?:本公司|本集团|{re.escape(compact(name))}|公司)(?:的)?")
    owner = issuer.search(text[:70])
    # A product list such as "2、服务器：通用服务器..." may omit the issuer.
    titled_product = re.match(r"^(?:\d+[、.]|[（(][一二三四五六七八九十][）)])([^:]{1,20}):", text)
    if titled_product and table.fullmatch(titled_product[1]):
        return True
    if not owner or re.search(r"客户|友商|可比公司|合作伙伴|竞争对手|同行", text[:owner.start()]):
        return False
    for predicate in AFFIRMS.finditer(text, owner.end(), min(len(text), owner.end() + 52)):
        if WRONG_ROLE.search(text[owner.end():predicate.end()]):
            continue
        for occurrence in phrase.finditer(text, predicate.end(), min(len(text), predicate.end() + 115)):
            if evidence_position(text, predicate.end(), occurrence.end()):
                return True
    return False


class TextRetrieval:
    def __init__(self, reports, pages, tasks):
        self.reports = reports
        self.by_company = defaultdict(list)
        requested = defaultdict(set)
        for task in tasks:
            for row in task["candidates"]:
                requested[row["symbol"]].add(task["category_id"])
        for source_id, (_, report) in reports.items():
            categories = requested.get(report["symbol"], ())
            if not categories:
                continue
            for number, page in pages[source_id].items():
                for quote, revenue_context in passages(page):
                    text = compact(quote)
                    terms = tuple(text.count(term) for term in INTENT)
                    length = len(WORD.findall(text))
                    for category in categories:
                        phrase, table = TAXONOMY[category]
                        matches = len(phrase.findall(text)) if not revenue_context else max(
                            len(phrase.findall(text)), len(table.findall(text)))
                        self.by_company[report["symbol"], category].append(Passage(
                            source_id, number, quote, length, (matches, *terms), revenue_context))

    def select(self, task, companies):
        start, end = limits(task["as_of"])
        category = task["category_id"]
        rows = {}
        for candidate in task["candidates"]:
            symbol = candidate["symbol"]
            rows[symbol] = [p for p in self.by_company[symbol, category]
                            if start <= self.reports[p.sid][1]["available_at"] <= end]
        population = [p for values in rows.values() for p in values]
        count = len(population)
        if not count:
            return {}, 0
        db_length = sum(p.length for p in population) / count
        df = [sum(p.frequencies[i] > 0 for p in population) for i in range(len(INTENT) + 1)]
        weights = [math.log(1 + (count - n + .5) / (n + .5)) for n in df]
        weights[0] *= 2

        def relevance(p):
            norm = 1.2 * (.25 + .75 * p.length / db_length)
            score = sum(weight * freq * 2.2 / (freq + norm) for weight, freq in zip(weights, p.frequencies))
            available = self.reports[p.sid][1]["available_at"]
            return score, available, -p.page, p.sid, p.quote

        selected = {}
        examined = 0
        for symbol, eligible in rows.items():
            top = sorted((p for p in eligible if p.frequencies[0]), key=relevance, reverse=True)[:TOP_K]
            for passage in top:
                examined += 1
                if supports_business(passage, companies[symbol]["name"], category):
                    selected[symbol] = filing_ref(self.reports[passage.sid][1], passage.page, passage.quote)
                    break
        return selected, examined


def graph_select(history, task):
    symbols = [row["symbol"] for row in task["candidates"]]
    snapshot = history.snapshot(task["as_of"], symbols)
    sources = {source["id"]: source for source in snapshot["sources"]}
    selected = {}
    for edge in snapshot["edges"]:
        if edge["target"] != task["category_id"]:
            continue
        source = sources[edge["source_ids"][0]]
        report_id = source["id"].rsplit(":p", 1)[0]
        selected[edge["source"].removeprefix("issuer:")] = {
            "source_id": report_id, "title": source["title"], "url": source["url"],
            "available_at": source["available_at"], "published_at": source["published_at"],
            "page": source["page"], "quote": edge["evidence"],
        }
    return selected


def score(case, selected, references, reports, pages):
    start, end = limits(case["as_of"])
    decisions = []
    for symbol, expected in references.items():
        ref = selected.get(symbol)
        valid_citation = False
        future = False
        if ref:
            source = reports[ref["source_id"]][1]
            available = source["available_at"]
            future = available > end
            valid_citation = (bool(ref["quote"]) and ref["quote"] in pages[ref["source_id"]][ref["page"]] and
                              ref["available_at"] == available and ref["published_at"] == source["published_at"] and
                              source["symbol"] == symbol and
                              start <= available <= end and ref["url"] == filing_ref(source, ref["page"], "")["url"])
        decisions.append({"symbol": symbol, "expected": expected["expected"], "selected": bool(ref),
                          "citation_verified": valid_citation, "future_citation": future, "evidence": ref})
    return decisions


def metrics(groups):
    rows = [row for group in groups for row in group]
    tp = sum(row["selected"] and row["expected"] for row in rows)
    fp = sum(row["selected"] and not row["expected"] for row in rows)
    fn = sum(not row["selected"] and row["expected"] for row in rows)
    tn = len(rows) - tp - fp - fn
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            "exact_sets": sum(all(r["selected"] == r["expected"] for r in group) for group in groups),
            "verified_citations": sum(row["citation_verified"] for row in rows),
            "true_peers_with_verified_citations": sum(row["expected"] and row["citation_verified"] for row in rows),
            "future_citations": sum(row["future_citation"] for row in rows)}


def sensitivity(results):
    # The archive explicitly mentions contract manufacturing. Score both
    # interpretations of this case without changing the frozen manual label.
    return {"case": "T02", "symbol": "300394.SZ", "alternative_label": True,
            "reason": "若将专门提供光模块代工服务计入光模块产品同行，则该公司应纳入。",
            "summary": {name: metrics([
                [{**row, "expected": True} if task["id"] == "T02" and row["symbol"] == "300394.SZ" else row
                 for row in task[name]] for task in results
            ]) for name in ("graph", "retrieval")}}


def benchmark(graph_path, corpus, task_path):
    graph = GraphHistory.from_file(graph_path)
    task_data = load_json(task_path)
    tasks = task_data["cases"]
    candidates = {candidate["symbol"] for task in tasks for candidate in task["candidates"]}
    reports = archive(corpus, graph.companies)
    source_fingerprint = hashlib.sha256("\n".join(
        f"{sid} {r['available_at']} {r['pdf_sha256']} {r['text_sha256']}" for sid, (_, r) in sorted(reports.items())
    ).encode("utf-8")).hexdigest()
    pages = {sid: dict(checked_pages(folder, r)) for sid, (folder, r) in reports.items() if r["symbol"] in candidates}
    refs = validate_tasks(task_data, reports, pages, graph.companies)
    text = TextRetrieval(reports, pages, tasks)
    results = []
    for task in tasks:
        gid = task["id"]
        reference = refs[gid]
        found, examined = text.select(task, graph.companies)
        results.append({"id": gid, "as_of": task["as_of"], "category_id": task["category_id"],
                        "category": BUSINESSES[task["category_id"]][0],
                        "candidates": [{"symbol": k, "name": graph.companies[k]["name"], **v}
                                       for k, v in reference.items()],
                        "retrieval_passages_reviewed": examined,
                        "graph": score(task, graph_select(graph, task), reference, reports, pages),
                        "retrieval": score(task, found, reference, reports, pages)})
    return {"schema_version": "filing-peer-benchmark-v1", "graph_sha256": sha256(graph_path),
            "tasks_sha256": sha256(task_path), "archive_manifest_sha256": source_fingerprint,
            "input_reports": len(reports), "candidate_reports": len(pages), "evidence_days": EVIDENCE_DAYS,
            "retrieval_top_k_per_company": TOP_K,
            "scope": task_data["scope"], "task_count": len(results),
            "summary": {name: metrics([row[name] for row in results]) for name in ("graph", "retrieval")},
            "sensitivity": sensitivity(results),
            "cases": results}


def main():
    directory = ROOT / "data" / "final_benchmark"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT / ".fingraph" / "corpus")
    parser.add_argument("--graph", type=Path, default=ROOT / "data" / "final_graph" / "graph.json")
    parser.add_argument("--tasks", type=Path, default=directory / "tasks.json")
    parser.add_argument("--output", type=Path, default=directory / "results.json")
    parser.add_argument("--validate-only", action="store_true", help="校验人工标注，不运行图谱或检索评分")
    args = parser.parse_args()
    if args.validate_only:
        graph = GraphHistory.from_file(args.graph)
        task_data = load_json(args.tasks)
        reports = archive(args.corpus, graph.companies)
        sids = {"src:filing-" + row["report"] for task in task_data["cases"] for row in task["candidates"] if "report" in row}
        pages = {sid: dict(checked_pages(*reports[sid])) for sid in sids}
        refs = validate_tasks(task_data, reports, pages, graph.companies)
        print(f"已验证 {len(refs)} 题、{sum(map(len, refs.values()))} 个标注")
        return
    result = benchmark(args.graph, args.corpus, args.tasks)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
