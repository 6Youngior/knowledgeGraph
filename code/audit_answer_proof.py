"""Retrospective evidence ledger. Never import this module into the live agent or its tools."""
from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from audit_rag_pair import DATA, build as rag_replay, require
from filing_archive import normalized
from final_graph import GraphHistory
from historical_research import historical_peer_financial_review

FILE = "final_benchmark/answer_proof.json"
FIN = "892d75f792dc6d035abde181e616be6f362db6dcb170e5fc94353a5b7af647b7"
WORKFLOW = "4bd71edae19feacf571892d3f35541015ceaa60dfe2150fa69e4854eadbe4d53"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path, expected):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(sha(raw) == expected, f"snapshot changed: {path.name}")
    return json.loads(raw)


def receipt(doc, symbol, page, cutoff):
    require(doc["symbol"] == symbol and doc["available_at"] <= cutoff and doc["published_at"] <= cutoff
            and type(page) is int and 1 <= page <= doc["pages"], "invalid issuer, cutoff or page")
    return {"symbol": symbol, "source_id": doc["id"], "title": doc["title"],
            "published_at": doc["published_at"], "page": page, "url": doc["url"] + "#page=" + str(page)}


def gold(task, docs):
    """Reference labels are for display/scoring only, never substituted for retrieved pages."""
    rows = []
    for c in task["candidates"]:
        doc = docs["src:filing-" + c["report"]] if "report" in c else None
        ref = receipt(doc, c["symbol"], c["page"], task["as_of"]) if doc else None
        rows.append({"symbol": c["symbol"], "expected": c["expected"], "reference": ref})
    return rows


def review_key(category, symbol, ref):
    keys = {"category": category, "symbol": symbol, "source_id": ref["source_id"],
            "page": ref["page"], "quote": normalized(ref["quote"])}
    return sha(json.dumps(keys, sort_keys=True).encode())


def financial_row(task, scored, graph, data, docs, decisions, expected, verify=None):
    day, period, cat = task["as_of"], task["period_end"], task["category_id"]
    require(all(scored[k] == task[k] for k in ("id", "as_of", "category_id", "period_end")), "mismatched task")
    symbols = [r["symbol"] for r in task["candidates"]]
    if verify:
        for c in task["candidates"]:
            verify(docs["src:filing-" + c["report"]], c["page"], c["anchor"])
    # Original 390-observation graph only. No peer corrections or additional sector observations.
    answer = historical_peer_financial_review(data, day, cat, day, period, symbols, graph=graph)
    base, other = scored["graph"], scored["bm25"]
    require([r["symbol"] for r in answer["ranked"]] == base["ranked_symbols"]
            and [r["symbol"] for r in answer["without_financials"]] == base["period_unavailable"],
            f"financial answer drift: {task['id']}")
    pages, rows = {}, []

    def take(sid, page, role, quote):
        doc = docs[sid]
        ref = receipt(doc, sym, page, day)
        record = pages.setdefault((sid, page), {**ref, "name": row["name"], "roles": set()})
        record["roles"].add(role)
        if verify:
            verify(doc, page, quote)

    for row in answer["ranked"] + answer["without_financials"]:
        sym, ref = row["symbol"], row["evidence"]
        require(decisions[review_key(cat, sym, ref)] is True, "citation not approved")
        take(ref["source_id"], ref["page"], "business", ref["quote"])
        if "statement" not in row:
            continue
        statement = row["statement"]
        sid = statement["source_id"]
        control = expected[sym, period]
        require(control["source_id"] == sid and statement["period_end"] == period, "wrong report")
        values = {}
        for metric, fact in statement["values"].items():
            for page_field, quote_field, role in (("page", "quote", metric), ("unit_page", "unit_quote", "unit"),
                                                 ("column_page", "column_quote", "column")):
                take(sid, fact[page_field], role, fact[quote_field])
            figure = control["figures"][metric]
            unit = Decimal(control["yuan_per_printed_unit"])
            printed = Decimal(figure["printed"])
            tolerance = unit.scaleb(printed.as_tuple().exponent) / 2
            require(printed * unit == Decimal(figure["amount_cny"])
                    and abs(printed * unit - Decimal(fact["amount_cny"])) <= tolerance, "amount mismatch")
            receipt(docs[sid], sym, figure["page"], day)
            if verify:
                verify(docs[sid], figure["page"], figure["printed"], amount=True)
            values[metric] = {"amount_cny": fact["amount_cny"], "page": fact["page"],
                              "reference_summary_page": figure["page"]}
        rows.append({"symbol": sym, "name": row["name"], "parent_margin_pct": row["parent_margin_pct"],
                     "five_day_change_pct": round(row["five_day_change_pct"], 6),
                     "statement_source_id": sid, "values": values})
    require(len(pages) == base["pages_examined"], "graph page count not reproduced")
    unique = [{**r, "roles": sorted(r["roles"])} for _, r in sorted(pages.items())]
    return {"as_of": day, "period_end": period, "category": cat,
            "price_dates": [answer["start_date"], answer["end_date"]], "reference_candidates": gold(task, docs),
            "graph": {**base, "pages": unique, "ranked": rows, "origin": "reconstructed_from_pinned_inputs"},
            "bm25": {**other, "pages": None, "origin": "archived_scorecard_no_page_trace"}}


def generative_row(task, case, pair, docs, companies):
    methods = {}
    for mode in ("rag", "graph"):
        rows = []
        for r in case["results"][mode]["rows"]:
            sym = r["symbol"]
            ref = receipt(docs[r["source_id"]], sym, r["page"], task["as_of"])
            require(ref["url"] == r["evidence"]["url"] and r["citation_verified"], "incorrect archived link")
            rows.append({**ref, "name": companies[sym]["name"], "change_pct": r["change_pct"],
                         "quote_sha256": sha(r["quote"].encode())})
        methods[mode] = {"complete": pair["results"][mode]["complete"], "answer": rows}
    added = [r for r in methods["graph"]["answer"]
             if r["symbol"] not in {a["symbol"] for a in methods["rag"]["answer"]}]
    require([r["symbol"] for r in added] == [r["symbol"] for r in pair["graph_additions"]], "union differs")
    # Preserve original rounded RAG numbers; order by unrounded archive returns.
    prices = {r["symbol"]: r["actual_change_pct"] for mode in ("graph", "rag")
              for r in case["results"][mode]["rows"]}
    merged = sorted(methods["rag"]["answer"] + added, key=lambda r: (-prices[r["symbol"]], r["symbol"]))
    return {"as_of": task["as_of"], "category": task["category_id"], "price_dates": case["price_dates"],
            "reference_candidates": gold(task, docs), **methods, "union": {**pair["results"]["union"],
            "ranked_symbols": [r["symbol"] for r in merged], "added_symbols": [r["symbol"] for r in added]}}


def sensitivity(records):
    matched = {k: c for k, c in records.items() if c["graph"]["complete"] and c["bm25"]["complete"]}
    def sums(skip=None):
        return {m: sum(c[m]["pages_examined"] for k, c in matched.items() if k != skip) for m in ("graph", "bm25")}
    return {"matched": list(matched), "pages": sums(), "leave_one_out": {k: sums(k) for k in matched}}


def build(data=DATA, verify_f02=None):
    folder = data / "final_benchmark"
    fin = load(folder / "peer_financial_results.json", FIN)
    work = load(folder / "workflow_results.json", WORKFLOW)
    ft = load(folder / "peer_financial_tasks.json", fin["tasks_sha256"])
    review = load(folder / "peer_financial_citations.json", fin["review_sha256"])
    require(review["tasks_sha256"] == fin["tasks_sha256"], "wrong review set")
    graph = GraphHistory(load(data / "final_graph/research_graph.json", fin["graph_sha256"]))
    load(data / "final_graph/filing_financials.json", fin["financials_sha256"])
    require(work["market_sha256"] == fin["market_history_sha256"], "different price histories")
    docs = {r["id"]: r for r in map(json.loads, (data / "corpus/documents.jsonl").read_bytes().splitlines())
            if r["complete"] and r["version_status"] == "original_filing"}
    fingerprint = "\n".join(f"{sid} {r['available_at']} {r['pdf_sha256']} {r['text_sha256']}"
                            for sid, r in sorted(docs.items()))
    require(sha(fingerprint.encode()) == work["source_manifest_sha256"] == fin["archive_manifest_sha256"],
            "source manifest changed")
    pairs = rag_replay(data)
    controls = {(r["symbol"], r["period_end"]): r for r in ft["financial_reference"]}
    financial = {t["id"]: financial_row(t, scored, graph, data, docs, review["decisions"], controls,
                                        verify_f02 if t["id"] == "F02" else None)
                 for t, scored in zip(ft["cases"], fin["cases"], strict=True)}
    diagnostics = sensitivity(financial)
    require(diagnostics["pages"] == fin["quality_matched"]["pages"]
            and diagnostics["matched"] == fin["quality_matched"]["tasks"], "matched selection drift")
    gt = load(folder / "tasks.json", work["tasks_sha256"])
    generative = {t["id"]: generative_row(t, work["cases"][t["id"]], p, docs, graph.companies)
                  for t, p in zip(gt["cases"], pairs["cases"], strict=True)}
    return {"schema": "fingragh-retrospective-answer-proof-v1", "financial_receipt_sha256": FIN,
            "workflow_receipt_sha256": WORKFLOW, "archive_manifest_sha256": sha(fingerprint.encode()),
            "boundary": "复盘专用，禁止作为当期推理输入。reference 是评分依据；bm25.pages 为 null 表示未保存逐页日志。",
            "financial": financial, "matched_sensitivity": diagnostics, "generative": generative}


def page_verifier(cache):
    """Optional independent check against the exact local PDFs, not a reconstruction of BM25 reads."""
    pages = {}
    checked = set()
    def verify(doc, page, text, amount=False):
        sid = doc["id"]
        if sid not in pages:
            import pymupdf
            pdf = cache / (doc["pdf_sha256"] + ".pdf")
            require(sha(pdf.read_bytes()) == doc["pdf_sha256"], f"wrong PDF: {sid}")
            with pymupdf.open(pdf) as document:
                rows = [p.get_text("text", sort=True) for p in document]
            body = "\n\n".join(row.strip() for row in rows).strip()
            require(sha(body.encode()) == doc["text_sha256"], f"wrong text: {sid}")
            pages[sid] = rows
        source = normalized(pages[sid][page - 1])
        if amount:
            source = source.replace(",", "")
        require(normalized(text) in source, f"quote or printed amount missing on {sid}:{page}")
        checked.add((sid, page))
    return verify, checked


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--verify-f02", type=Path, help="optional directory of sha256.pdf original reports")
    args = parser.parse_args()
    verifier, visited = page_verifier(args.verify_f02) if args.verify_f02 else (None, None)
    proof = build(verify_f02=verifier)
    if visited is not None:
        print("F02 PDF pages including separate reference checks:", len(visited))
    target = DATA / FILE
    if args.write:
        target.write_text(json.dumps(proof, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
                          encoding="utf-8", newline="\n")
    else:
        require(proof == json.loads(target.read_bytes()), "answer proof differs from frozen inputs")
    print(proof["matched_sensitivity"])
