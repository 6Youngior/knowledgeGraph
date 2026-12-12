"""Reconcile the course graph, checked supplement, disclosure overlay and CNINFO manifest.

No PDF or network required for structure checks. Local PDF checks are separate and optional.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "graph.json": "26a0bfacc9daae15ab08263fa9fe13021b54914ef3581854c8056b4fc3e5fba6",
    "reviewed_supplement.json": "27f1a41ca8eb6f828fc35018b3b823043aadbcff6bb88a586754985ecea3e140",
    "research_graph.json": "1e4c8fa6fbb73af5db4deb5832cad4c350f5fce0759b189f24e6028cb70acc4f",
    "peer_disclosures.json": "679eaa827ff4ef0c358ec081923254018733d551ebe60087458e46db452e260a",
}
CATALOG_SHA = "9bd3c3ac70beb82e6c98c75f7590c469a9291f61e4452f7c4ae1b3e747473b13"
FIELDS = ("id", "symbol", "title", "url", "published_at", "available_at", "version_status",
          "pdf_sha256", "text_sha256")


def need(ok, error):
    if not ok:
        raise ValueError(error)


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def checked(path, expected):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    need(checksum(raw) == expected, f"{path.name}: 非已核验的课程快照，请单独复核版本。")
    return raw


def read_overlay(path, base):
    """Reviewed course addendum is fixed. Newer field work can extend its separate file."""
    obj = json.loads(checked(path, PINS[path.name]) if path.name in PINS else path.read_bytes())
    reports = index(base["reports"] + obj["reports"], lambda r: r["id"])
    for row in obj["observations"]:
        source = reports.get(row["source_id"])
        need(source is not None and source["symbol"] == row["symbol"]
             and source["available_at"] == row["available_at"]
             and period(source) <= source["published_at"] <= row["available_at"]
             and row["url"] == source["url"] + "#page=" + str(row["page"])
             and type(row["page"]) is int and row["page"] > 0
             and len(row["quote"].strip()) >= 8 and row["method"] == "reviewed_original_filing"
             and re.fullmatch(r"https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d{2}-\d{2}/\d+\.pdf",
                              source["url"], re.I), "补充披露的证券、原文链接、页码或日期不一致")
    return obj


def merged_course(base, reports, observations):
    """Use effective rows, not the stale statistics of the underlying graph."""
    stats = {**base["stats"], "used_reports": len(reports),
             "companies_with_evidence": len({o["symbol"] for o in observations}),
             "distinct_relationships": len({(o["symbol"], o["category_id"]) for o in observations}),
             "dated_observations": len(observations),
             "observations_by_year": dict(sorted(Counter(o["available_at"][:4] for o in observations).items())),
             "observations_by_rule": dict(sorted(Counter(o["method"] for o in observations).items()))}
    return {**base, "reports": reports, "observations": observations, "stats": stats}


def period(report):
    match = re.search(r"(20\d\d)年(半?)年度报告", report["title"])
    need(match, f"{report['id']}: 无法确认财报期末")
    return match[1] + ("-06-30" if match[2] else "-12-31")


def index(rows, key):
    result = {key(row): row for row in rows}
    need(len(rows) == len(result), "来源或业务观察重复")
    return result


def validate_row(row, source, doc):
    sid = row["source_id"]
    need(doc.get("complete") and doc["version_status"] == "original_filing"
         and all(doc[k] == source[k] for k in FIELDS), f"{sid}: 来源与目录不一致")
    need(sid == source["id"] == "src:filing-" + source["pdf_sha256"][:24]
         and row["symbol"] == source["symbol"], f"{sid}: 证券或 PDF 不匹配")
    need(row["available_at"] == source["available_at"] and
         date.fromisoformat(period(source)) <= date.fromisoformat(source["published_at"])
         <= date.fromisoformat(row["available_at"]), f"{sid}: 时点不一致")
    need(type(row["page"]) is int and 1 <= row["page"] <= doc["pages"]
         and row["url"] == source["url"] + "#page=" + str(row["page"])
         and re.fullmatch(r"https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d{2}-\d{2}/\d+\.pdf",
                          source["url"], re.I), f"{sid}: 页码或原文链接不匹配")
    need(isinstance(row["quote"], str) and len(row["quote"].strip()) >= 8, f"{sid}: 引文为空")


def reconcile(data, include_refresh=True):
    from final_graph import GraphHistory, peer_graph_payload
    folder = data / "final_graph"
    inputs = {name: json.loads(checked(folder / name, sha)) for name, sha in PINS.items()}
    manifest = checked(data / "corpus/documents.jsonl", CATALOG_SHA)
    docs = index([json.loads(line) for line in manifest.splitlines() if line.strip()], lambda r: r["id"])
    full = peer_graph_payload(data, include_refresh=include_refresh)
    history = GraphHistory(full)
    reports = index(full["reports"], lambda r: r["id"])
    key = lambda o: (o["source_id"], o["category_id"])
    all_rows = index(full["observations"], key)
    frozen = index(inputs["graph.json"]["observations"], key)
    manual = index(inputs["reviewed_supplement.json"]["observations"], key)
    overlay = index(inputs["peer_disclosures.json"]["observations"], key)
    refresh_path = folder / "industry_refresh.json"
    extra = index(json.loads(refresh_path.read_bytes())["observations"], key) if (
        include_refresh and refresh_path.is_file()) else {}
    need(len(all_rows) == len(frozen) + len(manual) + len(overlay) + len(extra)
         and set(all_rows) == set(frozen) | set(manual) | set(overlay) | set(extra), "证据分层不一致")
    need({key[0] for key in all_rows} == set(reports), "存在无来源观察或未引用报告")
    for k, row in all_rows.items():
        original = frozen.get(k) or manual.get(k) or overlay.get(k) or extra[k]
        need(all(row[field] == value for field, value in original.items()), f"{k}: 补录改变了原观察")
        validate_row(row, reports[k[0]], docs[k[0]])
    return history, full, docs


def pdf_checks(graph, docs, cache, strict=False):
    """Never classify a metadata-only check as a PDF verification."""
    grouped = {}
    for o in graph["observations"]:
        grouped.setdefault(o["source_id"], []).append(o)
    checked_reports, quotes = [], 0
    for sid, rows in sorted(grouped.items()):
        doc = docs[sid]
        pdf = cache / (doc["pdf_sha256"] + ".pdf")
        if not pdf.is_file():
            continue
        need(checksum(pdf.read_bytes()) == doc["pdf_sha256"], f"{sid}: PDF 摘要不符")
        from prepare_documents import pdf_pages
        pages = pdf_pages(pdf, "text", 600)
        text = "\n\n".join(p["text"].strip() for p in pages).strip()
        need(len(pages) == doc["pages"] and checksum(text.encode()) == doc["text_sha256"], f"{sid}: 解析正文不符")
        for row in rows:
            need(row["quote"] in pages[row["page"] - 1]["text"], f"{sid}: 引文未在原页找到")
            quotes += 1
        checked_reports.append(sid)
    missing = len(grouped) - len(checked_reports)
    need(not strict or not missing, f"仍缺 {missing} 份被引用 PDF")
    return {"verified_report_ids": checked_reports, "verified_quotes": quotes, "missing_reports": missing}

def trace(data, as_of, symbols, category):
    """Each side of a candidate peer link must have its own visible, unexpired source."""
    from final_graph import EVIDENCE_DAYS
    history, full, _ = reconcile(data)
    day = date.fromisoformat(as_of)
    need(day.isoformat() == as_of and category in history.categories, "日期或业务类别不合法")
    resolved = history.resolve_symbols(symbols)
    current = history.business_evidence(as_of, category, resolved)
    rows = []
    for symbol in resolved:
        visible = sorted((o for o in full["observations"] if o["symbol"] == symbol and
                          o["category_id"] == category and o["available_at"] <= as_of),
                         key=lambda o: (o["available_at"], o["source_id"]), reverse=True)
        timeline = []
        for o in visible:
            source = history.reports[o["source_id"]]
            last = date.fromisoformat(o["available_at"]) + timedelta(days=EVIDENCE_DAYS)
            tag = ("active" if current.get(symbol, {}).get("source_id") == source["id"]
                   else "expired" if last < day else "superseded")
            timeline.append({"status": tag, "period_end": period(source), "published_at": source["published_at"],
                             "available_at": o["available_at"], "last_eligible_if_not_replaced": last.isoformat(),
                             "source_id": source["id"], "title": source["title"], "pdf_sha256": source["pdf_sha256"],
                             "page": o["page"], "url": o["url"], "quote": o["quote"], "method": o["method"],
                             "quote_sha256": checksum(o["quote"].encode())})
        rows.append({"symbol": symbol, "name": history.companies[symbol]["name"],
                     "supported": symbol in current, "history": timeline})
    return {"as_of": as_of, "category": history.categories[category], "relation": "DISCLOSES_BUSINESS",
            "all_supported": all(r["supported"] for r in rows), "issuers": rows,
            "boundary": "共同披露该业务只能支持候选可比关系，不能证明两家互为客户、供应商或收入敞口相同。"}


def audit(data, cache=None, strict=False, include_refresh=True):
    _, graph, docs = reconcile(data, include_refresh)
    catalog_periods = Counter(period(r) for r in docs.values()
                              if r["complete"] and r["version_status"] == "original_filing")
    layers = {k: len(json.loads((data / "final_graph" / v).read_bytes())["observations"])
              for k, v in (("frozen", "graph.json"), ("reviewed", "reviewed_supplement.json"),
                           ("peer_disclosures", "peer_disclosures.json"))}
    layers["industry_refresh"] = len(graph["observations"]) - sum(layers.values())
    result = {"layers": layers,
              "originals_by_period": dict(sorted(catalog_periods.items())),
              "checked": "published_metadata_and_layer_lineage", "stats": graph["stats"],
              "periods": dict(sorted(Counter(period(r) for r in graph["reports"]).items())),
              "pdf_checks": None}
    need(not strict or cache is not None, "严格核验须指定 PDF 缓存")
    if cache is not None:
        result["pdf_checks"] = pdf_checks(graph, docs, cache, strict)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--pdf-cache", type=Path)
    parser.add_argument("--require-all", action="store_true")
    parser.add_argument("--no-refresh", action="store_true", help="audit the 391-observation archive")
    parser.add_argument("--as-of")
    parser.add_argument("--symbols", nargs="+")
    parser.add_argument("--category")
    args = parser.parse_args()
    if args.as_of or args.symbols or args.category:
        if not (args.as_of and args.symbols and args.category) or args.pdf_cache or args.require_all or args.no_refresh:
            parser.error("路径模式须同时提供 --as-of、--symbols、--category，且不与 PDF 全量核验混用")
        result = trace(args.data, args.as_of, args.symbols, args.category)
    else:
        result = audit(args.data, args.pdf_cache, args.require_all, not args.no_refresh)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
