"""F02 fixed-peer filing lookup diagnostic. Never a partial BM25 run or a live tool."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from audit_answer_proof import DATA, FIN, load, require, sha
from filing_archive import normalized
from filing_financials import filing_financials
from final_benchmark import limits
from historical_research import join_peer_financials
from peer_financial_benchmark import raw_report_reader, report_period

FILE = "final_benchmark/f02_statement_cost.json"
PROOF = "ba2a64643b699517abf69c488087fde522b24f5409f637eb28559e4ed091ed6e"
PINS = {
    "extract_filing_financials.py": "00680678c43027ec9c81c6972d41f18453c46061c00fc3890db49ef1d97b233a",
    "peer_financial_benchmark.py": "8cc1adae5a9e16be5323198ee36eb0d27c2d37bff11c6e33e14ef4f04fb836a2",
    "filing_financials.py": "a056e5811dbc154873859a2e58e295ea2143599d40353cf97f8271241ab08d23",
    "historical_research.py": "68de338c7ea0e79420f5598ac7e2e21ca1f02f153abee23b7e81fc625e495e1f",
}
CATALOG = "9bd3c3ac70beb82e6c98c75f7590c469a9291f61e4452f7c4ae1b3e747473b13"


def scope(data):
    folder = data / "final_benchmark"
    result = load(folder / "peer_financial_results.json", FIN)
    tasks = load(folder / "peer_financial_tasks.json", result["tasks_sha256"])
    case = next(t for t in tasks["cases"] if t["id"] == "F02")
    query = {k: case[k] for k in ("id", "category_id", "as_of", "period_end")}
    query["candidates"] = [{"symbol": c["symbol"]} for c in case["candidates"]]
    symbols = {r["symbol"] for r in query["candidates"]}
    first, last = limits(query["as_of"])
    raw = (data / "corpus/documents.jsonl").read_bytes().replace(b"\r\n", b"\n")
    require(sha(raw) == CATALOG, "catalogue drift")
    reports = {r["id"]: (None, r) for r in map(json.loads, raw.splitlines()) if r["symbol"] in symbols
               and first <= r["available_at"] <= last and r["complete"] and r["version_status"] == "original_filing"}
    require(len(reports) == 20 and len({r["pdf_sha256"] for _, r in reports.values()}) == 20,
            "F02 requires all 20 distinct reports")
    return query, reports, result


def verified_pages(cache, reports):
    """Fail before retrieval if a single file, byte hash, page count or full text hash differs."""
    files = {sid: cache / (r["pdf_sha256"] + ".pdf") for sid, (_, r) in reports.items()}
    missing = [sid for sid, file in files.items() if not file.is_file()]
    require(not missing, f"missing {len(missing)} F02 PDF(s): {missing}")
    for sid, file in files.items():
        require(sha(file.read_bytes()) == reports[sid][1]["pdf_sha256"], f"wrong PDF {sid}")
    import pymupdf
    pages = {}
    for sid, file in files.items():
        with pymupdf.open(file) as doc:
            rows = {i + 1: page.get_text("text", sort=True) for i, page in enumerate(doc)}
        full = "\n\n".join(x.strip() for x in rows.values()).strip()
        require(len(rows) == reports[sid][1]["pages"] and sha(full.encode()) == reports[sid][1]["text_sha256"],
                f"wrong text {sid}")
        pages[sid] = rows
    return pages


class Visits(set):
    """Record actual inspection order including revisits; benchmark reports unique (report,page) only."""
    def __init__(self):
        super().__init__()
        self.order = []

    def add(self, pair):
        self.order.append(pair)
        super().add(pair)

    def update(self, pairs):
        for pair in pairs:
            self.add(pair)


def page_keys(pairs):
    return [f"{sid}#page={page}" for sid, page in pairs]


def answer_pages(answer):
    cites = set()
    for row in answer["ranked"] + answer["without_financials"]:
        ref = row["evidence"]
        cites.add((ref["source_id"], ref["page"]))
        if "statement" in row:
            st = row["statement"]
            for fact in st["values"].values():
                for field in ("page", "unit_page", "column_page"):
                    cites.add((st["source_id"], fact[field]))
    return cites



def fixed_scope(data):
    query, reports, result = scope(data)
    case = load(data / "final_benchmark/answer_proof.json", PROOF)["financial"]["F02"]
    keys = {r["reference"]["source_id"] for r in case["reference_candidates"]}
    keys.update(r["source_id"] for r in case["graph"]["pages"])
    fixed = {r["symbol"] for r in case["graph"]["ranked"]}
    available = {sid for sid, (_, doc) in reports.items()
                 if doc["symbol"] in fixed and report_period(doc) == query["period_end"]}
    require(len(keys) == 6 and keys <= reports.keys() and len(fixed) == 3 and
            len(available) == 3 and available <= keys, "incomplete fixed table scope")
    return case, {k: reports[k] for k in sorted(keys)}, result


class Book(dict):
    """Track full title walks separately from statement pages charged by the benchmark."""
    def __init__(self, rows):
        super().__init__(rows)
        self.walked = []

    def items(self):
        for page, text in super().items():
            self.walked.append(page)
            yield page, text


def build(cache, data=DATA):
    for name, digest in PINS.items():
        raw = Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        require(sha(raw) == digest, f"lookup code drift: {name}")
    case, reports, result = fixed_scope(data)
    pages = {sid: Book(book) for sid, book in verified_pages(cache, reports).items()}
    load(data / "final_graph/filing_financials.json", result["financials_sha256"])
    day, end = case["as_of"], case["period_end"]
    # Hold the three existing decisions fixed; pass neither the target margins nor the target order.
    peers = {"ranked": sorted([{"symbol": p["symbol"], "evidence": {"source_id": p["source_id"], "page": p["page"]}}
                               for p in case["graph"]["pages"] if "business" in p["roles"]], key=lambda r: r["symbol"])}
    visits = Visits()
    raw = join_peer_financials(peers, end, raw_report_reader(reports, pages, day, end, visits))
    inspected = set(visits)
    walked = {sid: len(book.walked) for sid, book in pages.items() if book.walked}
    require(len(walked) == 3 and all(pages[s].walked == list(pages[s]) for s in walked), "unexpected title scan")

    def indexed(symbol):
        return filing_financials(data, symbol, day, 1, latest=day, period_end=end)["reports"][0]

    lookup = join_peer_financials(peers, end, indexed)
    require(raw == lookup and not raw["without_financials"], "table details differ")
    cites = answer_pages(raw)
    require(cites == {(p["source_id"], p["page"]) for p in case["graph"]["pages"]}, "citation drift")
    records = []
    for r, control in zip(raw["ranked"], case["graph"]["ranked"], strict=True):
        st = r["statement"]
        sid = st["source_id"]
        require(r["symbol"] == control["symbol"] == reports[sid][1]["symbol"] and
                r["parent_margin_pct"] == control["parent_margin_pct"] and
                sid == control["statement_source_id"], "ranking or issuer drift")
        for metric, fact in st["values"].items():
            require(control["values"][metric]["amount_cny"] == fact["amount_cny"], "amount drift")
            for prefix in ("", "unit_", "column_"):
                quote = normalized(fact[prefix + "quote"])
                require(quote and quote in normalized(pages[sid][fact[prefix + "page"]]), "citation mismatch")
        records.append({"symbol": r["symbol"], "statement_source_id": sid, "title_walk_pages": walked[sid],
                        "statement_inspection_sequence": [p for key, p in visits.order if key == sid],
                        "parent_margin_pct": r["parent_margin_pct"]})
    return {"schema": "fingragh-f02-fixed-statements-v1", "kind": "conditional_retrospective_no_bm25",
            "as_of": day, "period_end": end, "verified_reports": sorted(reports), "answer_sha256": PROOF,
            "lookup_code": PINS, "ranked": records, "raw_title_walk_pages": sum(walked.values()),
            "both_cited": page_keys(sorted(cites)), "raw_only_extra": page_keys(sorted(inspected - cites)),
            "indexed_examined": len(cites), "raw_examined": len(inspected | cites)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-cache", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = build(args.pdf_cache)
    target = DATA / FILE
    if args.write:
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8", newline="\n")
    else:
        require(result == json.loads(target.read_bytes()), "saved reconstruction differs")
    print({k: result[k] for k in ("raw_title_walk_pages", "indexed_examined", "raw_examined")})
