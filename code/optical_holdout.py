"""Frozen optical-role transfer audit. Predictions never take reviews as input."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date, timedelta
from pathlib import Path

import optical_role_audit as base

DATA = base.DATA
OUT = DATA / "optical_holdout"
METHODS = (*base.METHODS, "prior_graph")
PRIOR_READERS = ("prior_search_rules", "prior_graph_pages_rules")
FROZEN = {"cold": "f01fe1384a9d822643e0e735cb385b93d162b45dd06d4db4faff24e926c36bb8",
          "temporal": "d688640f50d78a35347fc1daa6cd8372ffd71bc0a32ab271e953e3c0de27d774"}
REVIEW_HASH = {"cold": "3f14e604c130243a7d9d276e80e71a11c2688dea214dc08295947fef21005951",
               "temporal": "d5213b6df248d42dd4d732ab40c6cf13a8355703a16b4b7feee3bb840bae934d"}
# Normalize newlines for Windows checkouts; also pin the inputs to graph.classify.
PINS = {
    "code/optical_retrieval_audit.py": "5456b676419466fc3168eaa1ed704468a70e2cc5fc9ac0095d6c8d43abfd301a",
    "code/optical_role_audit.py": "faffc015f9e70ffe3d970e929e99cb79b5896a2f218f817ceb03e89809200a75",
    "code/optical_event_graph.py": "6ca2e10115c8542bf034aa6c14c38cf5ddc621cae28942feaee74e873d5c7dd3",
    "data/corpus/documents.jsonl": "9bd3c3ac70beb82e6c98c75f7590c469a9291f61e4452f7c4ae1b3e747473b13",
    "data/optical_events/relations.json": "94d5734764529ffcce6feb45f63431da7d1b59c17a223cb8d9d32c6298ab489a",
    "data/universe.json": "f85e4edd703e86214c46e4f4687092da14ef02a218c403d1c54a16b9c8d88b84",
}


def load(name, split="cold"):
    return json.loads((OUT / split / name).read_text(encoding="utf-8"))


def check_sources(docs):
    for name, expected in PINS.items():
        raw = (DATA.parent / name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("v17 input drift: " + name)
    catalogue = list(map(json.loads, (DATA / "corpus/documents.jsonl").read_text(
        encoding="utf-8").splitlines()))
    old = {str(r[k]) for r in catalogue for k in ("id", "url", "pdf_sha256", "text_sha256")}
    old.update(url for r in catalogue for url in r.get("urls", []))
    old.update(r["id"] for r in base.load("predictions.json")["rows"])
    for name in ("final_graph/graph.json", "final_graph/research_graph.json",
                 "optical_events/relations.json"):
        old.update(re.findall(r"src:filing-[a-f0-9]{24}", (DATA / name).read_text(encoding="utf-8")))
    if not docs:
        raise ValueError("empty holdout")
    seen = set()
    for d in docs:
        keys = {d[k] for k in ("id", "url", "pdf_sha256", "text_sha256", "doc_id")}
        if old & keys or seen & keys or len(keys) != 5:
            raise ValueError("reused or duplicate source")
        seen.update(keys)
        if (not re.fullmatch(r"[0-9]{6}\.(SZ|SH)", d["symbol"])
                or not re.fullmatch(r"[a-f0-9]{64}", d["pdf_sha256"])
                or not re.fullmatch(r"[a-f0-9]{64}", d["text_sha256"])
                or d["id"] != "src:filing-" + d["pdf_sha256"][:24]
                or not re.fullmatch(r"https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d\d-\d\d/\d+\.pdf",
                                    d["url"], re.I)
                or type(d["pages"]) is not int or d["pages"] <= 0
                or date.fromisoformat(d["published_at"]) > date.fromisoformat(d["available_at"])):
            raise ValueError("invalid filing metadata")


def absent(reason):
    # No indexed source is a missing answer, NOT a judgement of ambiguous evidence.
    return dict(role=None, pages=[], status=reason)


def prior(doc):
    day = date.fromisoformat(doc["available_at"]) - timedelta(days=1)
    row = next((r for r in base.graph.classify(day) if r["symbol"] == doc["symbol"]), None)
    if row is None:
        return absent("outside_pool")
    if not row["evidence"]:
        return absent("no_current_prior")
    ref = row["evidence"][0]
    if (ref["source_id"] == doc["id"] or any(e["source_id"] != ref["source_id"]
            or date.fromisoformat(e["available_at"]) > day for e in row["evidence"])):
        raise ValueError("leaking or mixed prior evidence")
    return dict(role=row["role"], pages=list(dict.fromkeys(e["page"] for e in row["evidence"])),
                source_id=ref["source_id"], available_at=ref["available_at"], status="prior_only")


def predict(docs, cache, fetch=False):
    check_sources(docs)
    previous = {d["symbol"]: prior(d) for d in docs}
    catalogue = {r["id"]: r for r in map(json.loads, (DATA / "corpus/documents.jsonl")
                 .read_text(encoding="utf-8").splitlines())}
    sources = [catalogue[r["source_id"]] for r in previous.values() if r["status"] == "prior_only"]
    if fetch:
        import httpx
        from restore_filing_corpus import download_pdf
        cache.mkdir(exist_ok=True, parents=True)
        with httpx.Client(timeout=60, follow_redirects=False) as client:
            for d in docs + sources:
                if not (cache / (d["pdf_sha256"] + ".pdf")).exists():
                    download_pdf(client, d, cache)
    rows = []
    for d in docs:
        pages = base.read_pages(d, cache)
        top = base.rank(pages)[:base.CAP]
        direct = dict(pages=top, role=base.decide([pages[p-1] for p in top]), status="read")
        current = next((r for r in base.graph.classify(d["available_at"])
                        if r["symbol"] == d["symbol"]), None)
        if current and any(e["source_id"] == d["id"] for e in current["evidence"]):
            raise ValueError("target already indexed")
        prior_row = previous[d["symbol"]]
        arms = {}
        if prior_row["status"] == "prior_only":
            old = catalogue[prior_row["source_id"]]
            old_pages = base.read_pages(old, cache)
            as_of = date.fromisoformat(d["available_at"]) - timedelta(days=1)
            selected, = [r for r in base.graph.classify(as_of) if r["symbol"] == d["symbol"]]
            cited = base.graph_pages(selected, old)
            if (not old["title"].endswith("2024年半年度报告") or cited != prior_row["pages"]
                    or old["available_at"] != prior_row["available_at"]):
                raise ValueError("unexpected historical source")
            arms["prior_source"] = {k: old[k] for k in (
                "id", "symbol", "url", "pages", "available_at", "pdf_sha256", "text_sha256")}
            for method, subset in zip(PRIOR_READERS, (base.rank(old_pages)[:base.CAP], cited)):
                arms[method] = dict(source_id=old["id"], pages=subset, status="prior_only",
                                    role=base.decide([old_pages[i-1] for i in subset]))
        # No exact-report citation exists in the frozen index. Do not borrow prior pages here.
        rows.append({**d, "search_rules": direct, "graph_pages_rules": absent("not_indexed"),
                     "graph": absent("not_indexed"), "prior_graph": prior_row, **arms})
    return dict(cap=base.CAP, rows=rows)


def metrics(pairs, method):
    covered = [(r[method]["role"], label) for r, label in pairs
               if r[method]["role"] is not None and label is not None]
    assigned = sum(p != "unknown" for p, _ in covered)
    correct = sum(p == y != "unknown" for p, y in covered)
    known = sum(y in base.PRODUCTS for _, y in pairs)
    return dict(covered_all=sum(r[method]["role"] is not None for r, _ in pairs),
                pages_all=sum(len(r[method]["pages"]) for r, _ in pairs),
                covered_scored=len(covered), assigned_scored=assigned,
                exact=sum(p == y for p, y in covered) if covered else None,
                known_correct=correct, known_precision=round(correct / assigned, 4) if assigned else None,
                known_recall=round(correct / known, 4) if known else None,
                overassigned=sum(p != "unknown" and y == "unknown" for p, y in covered))


def score(predictions, reviews, split="cold"):
    docs = load("manifest.json", split)
    methods = METHODS + (PRIOR_READERS if split == "temporal" else ())
    check_sources(docs)
    rows = predictions["rows"]
    if (base.digest(predictions) != FROZEN[split] or len(rows) != len(docs)
            or any({k: r[k] for k in d} != d for r, d in zip(rows, docs))
            or set(reviews) != {d["doc_id"] for d in docs}):
        raise ValueError("frozen predictions or cohort mismatch")
    pairs = [(r, base.review(r, reviews[r["doc_id"]])) for r in rows]
    if base.digest(reviews) != REVIEW_HASH[split]:
        raise ValueError("review archive drift")
    return dict(n=len(rows), issuers=len({r["symbol"] for r in rows}),
                pdf_pages=sum(r["pages"] for r in rows), agreed=sum(y is not None for _, y in pairs),
                known=sum(y in base.PRODUCTS for _, y in pairs),
                disputed=[r["doc_id"] for r, y in pairs if y is None],
                methods={m: metrics(pairs, m) for m in methods})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-cache", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--split", choices=list(FROZEN), help="default: report both separately")
    args = parser.parse_args()
    if args.fetch and not args.pdf_cache:
        parser.error("--fetch requires --pdf-cache")
    results = {}
    for split in ([args.split] if args.split else FROZEN):
        pred = (predict(load("manifest.json", split), args.pdf_cache, args.fetch)
                if args.pdf_cache else load("predictions.json", split))
        if base.digest(pred) != FROZEN[split]:
            raise ValueError("prediction drift")
        result = score(pred, load("reviews.json", split), split)
        if result != load("summary.json", split):
            raise ValueError("summary drift")
        results[split] = result
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
