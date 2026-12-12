"""Compare dated optical grouping against text-only rules. No inference calls."""
import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

import optical_event_graph as graph
from optical_retrieval_audit import DATA, SYMBOLS, rank, read_pages

OUT = DATA / "optical_roles"
PERIODS = {"2026-05-06": "2025年年度报告", "2026-11-04": "2026年半年度报告"}
CAP = 3
METHODS = ("search_rules", "graph_pages_rules", "graph")
PRODUCTS = {
    "module": r"光(?:通信|通讯|传输)?(?:收发)?模块",
    "assembly": r"光模块(?:代工|组装服务|委托加工|OEM|ODM)|(?:代工|组装)光模块",
    "component": r"光(?:通信|通讯|电子|有源|无源)?器件|光零组件|光组件|光纤连接器|光纤阵列",
    "chip": r"光芯片|激光器芯片|探测器芯片",
}
OWN = re.compile(r"公司|本集团|主营业务|主要业务|主要产品|产品收入|分产品|专业从事")
TRADE = re.compile(r"销售|出货|供货|交付|营业收入|实现收入|规模应用|批量应用|产业化|供应商")
BLOCK = re.compile(r"采购|外购|原材料|下游客户|拟开展|尚未|有望|预计|市场规模")
SERVICE = re.compile(PRODUCTS["assembly"], re.I)


def decide(pages):
    """Generic rule reader: no access to issuer IDs, rankings, labels or graph data."""
    found = set()
    mixed = False
    for page in pages:
        for sentence in re.split(r"[。；！？]", re.sub(r"\s+", "", page)):
            for role, pattern in PRODUCTS.items():
                for match in re.finditer(pattern, sentence, re.I):
                    left, right = sentence[:match.start()], sentence[match.end():]
                    window = left[-90:] + match.group() + right[:90]
                    if BLOCK.search(left[-20:] + match.group() + right[:20]):
                        continue
                    if role == "module":
                        if SERVICE.search(left[-5:] + match.group() + right[:6]):
                            continue
                        if re.search(r"(?:用于|应用于|为|面向|配套)$", left) or re.match(
                                r"厂商|客户|市场|行业|所需|用|的?零组件|的?原材料", right):
                            continue
                        if re.search(r"主要产品|产品类别|产品分类|产品名称|产品类型", window):
                            mixed = True
                    if OWN.search(window) and (TRADE.search(window) or
                            (role == "assembly" and re.search(r"提供|承接|开展", window))):
                        found.add(role)
    for role in PRODUCTS:
        if role in found:
            if mixed and role in {"component", "chip"}:
                return "unknown"
            return role
    return "unknown"


def cohort(catalogue, day, title):
    selected = {}
    for d in catalogue:
        if (d["symbol"] not in SYMBOLS or not d["complete"] or not d["title"].endswith(title)
                or d["version_status"] != "original_filing"
                or max(date.fromisoformat(d[k]) for k in ("published_at", "available_at"))
                > date.fromisoformat(day)):
            continue
        if d["symbol"] in selected:
            raise ValueError("duplicate filing")
        selected[d["symbol"]] = d
    if set(selected) != set(SYMBOLS):
        raise ValueError("incomplete cohort")
    return [selected[s] for s in SYMBOLS]


def graph_pages(row, doc):
    evidence = row["evidence"]
    if (not evidence or row["symbol"] != doc["symbol"]
            or any(e["source_id"] != doc["id"] or e["pdf_sha256"] != doc["pdf_sha256"]
                   for e in evidence)):
        raise ValueError("graph did not use the identical report")
    pages = list(dict.fromkeys(e["page"] for e in evidence))
    if len(pages) > CAP or any(type(p) is not int or not 1 <= p <= doc["pages"] for p in pages):
        raise ValueError("graph page budget or bounds")
    return pages


def predict(cache, fetch=False):
    catalogue = list(map(json.loads, (DATA / "corpus/documents.jsonl").read_text(
        encoding="utf-8").splitlines()))
    rows = []
    for day, title in PERIODS.items():
        docs = cohort(catalogue, day, title)
        if fetch:
            import httpx
            from restore_filing_corpus import download_pdf
            cache.mkdir(exist_ok=True, parents=True)
            with httpx.Client(timeout=60, follow_redirects=False) as client:
                for d in docs:
                    if not (cache / (d["pdf_sha256"] + ".pdf")).exists():
                        download_pdf(client, d, cache)
        classified = {r["symbol"]: r for r in graph.classify(day)}
        if set(classified) != set(SYMBOLS):
            raise ValueError("cohort mismatch")
        for d in docs:
            pages = read_pages(d, cache)
            direct = rank(pages)[:CAP]
            row = classified[d["symbol"]]
            curated = graph_pages(row, d)
            record = {k: d[k] for k in ("symbol", "id", "url", "pdf_sha256", "text_sha256",
                                          "published_at", "available_at", "pages")}
            record.update(as_of=day, graph={"role": row["role"], "pages": curated})
            for method, subset in (("search_rules", direct), ("graph_pages_rules", curated)):
                record[method] = dict(role=decide([pages[i-1] for i in subset]), pages=subset)
            rows.append(record)
    return dict(cap=CAP, rows=rows)


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


FROZEN = "5d581ad7c043585957793556222bb884daf8f02951a00232e95cc79c1254b4c7"


def review(row, pair):
    if len(pair) != 2:
        raise ValueError("need both reviews")
    for r in pair:
        if (r["role"] not in {*PRODUCTS, "unknown"} or not r["reason"].strip()
                or not 1 <= len(r["pages"]) <= 4
                or any(type(p) is not int or not 1 <= p <= row["pages"] for p in r["pages"])):
            raise ValueError("invalid source review")
    return pair[0]["role"] if pair[0]["role"] == pair[1]["role"] else None


def metrics(pairs, method):
    scored = [(r[method]["role"], label) for r, label in pairs if label is not None]
    assigned = sum(pred != "unknown" for pred, _ in scored)
    known = sum(label != "unknown" for _, label in scored)
    correct = sum(pred == label != "unknown" for pred, label in scored)
    return dict(assigned_all=sum(r[method]["role"] != "unknown" for r, _ in pairs),
                pages_returned_all=sum(len(r[method]["pages"]) for r, _ in pairs),
                exact=sum(pred == label for pred, label in scored),
                known_correct=correct, assigned_scored=assigned,
                known_precision=round(correct / assigned, 4) if assigned else None,
                known_recall=round(correct / known, 4) if known else None,
                overassigned=sum(pred != "unknown" and label == "unknown" for pred, label in scored))


def score(predictions, reviews):
    rows = predictions["rows"]
    if (digest(predictions) != FROZEN or set(reviews) != {r["id"] for r in rows}
            or len({r["blind_id"] for r in reviews.values()}) != len(rows)):
        raise ValueError("frozen prediction digest or review cohort mismatch")
    pairs = [(r, review(r, reviews[r["id"]]["reviews"])) for r in rows]
    summary = {}
    for day in (*PERIODS, "all"):
        subset = [(r, label) for r, label in pairs if day in ("all", r["as_of"])]
        summary[day] = dict(n=len(subset), pdf_pages=sum(r["pages"] for r, _ in subset),
                            agreed=sum(label is not None for _, label in subset),
                            known=sum(label in PRODUCTS for _, label in subset),
                            disputed=[r["id"] for r, label in subset if label is None],
                            methods={m: metrics(subset, m) for m in METHODS})
    return summary


def load(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-cache", type=Path, help="regenerate predictions from hash-checked PDFs")
    parser.add_argument("--fetch", action="store_true", help="fetch missing originals from CNINFO")
    args = parser.parse_args()
    if args.fetch and not args.pdf_cache:
        parser.error("--fetch requires --pdf-cache")
    predictions = predict(args.pdf_cache, args.fetch) if args.pdf_cache else load("predictions.json")
    print(json.dumps(score(predictions, load("reviews.json")), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
