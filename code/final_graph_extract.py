"""Extract dated business observations from the local, prepared PDF corpus."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from final_graph import EVIDENCE_DAYS, SCHEMA_VERSION
from final_graph_categories import BUSINESSES, GROUPS, ISSUER_ASSERTIONS, ISSUER_VOCABULARY


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_TYPES = {"original_filing", "archived_version"}
START = re.compile(r"^(?:[一二三四五六七八九十]+[、.]|\([一二三四五六七八九十]+\))?"
                   r"(?:报告期内)?公司(?:所?从事的(?:主要)?业务(?:[、,].{2,30})?|"
                   r"所[属处]行业及主营业务(?:情况)?(?:说明)?|主营业务情况)(?:情况|说明)?$")
END = re.compile(r"^(?:[一二三四五六七八九十]+[、.]|\([一二三四五六七八九十]+\))"
                 r"(?:报告期内)?(?:核心竞争力分析|主要经营情况|主营业务分析|面临的风险|风险因素|经营情况讨论与分析)")
TABLE = re.compile(r"^(?:主营业务)?分产品(?:情况)?$")
TABLE_END = re.compile(r"^(?:主营业务)?分(?:地区|行业|销售模式)(?:情况)?$|"
                       r"(?:产销量|成本分析|费用分析|研发投入|前五名|主要销售客户|主要供应商|合计|小计)")
ROW = re.compile(r"^\s*(?P<label>[^0-9][^\n]{1,50}?)\s{2,}"
                 r"(?P<current>\d[0-9,.]*)\s{2,}[-+]?\d[0-9,.]*%?(?:\s|$)")
STOP = re.compile(r"(?:主要|广泛)?(?:应用[于领域场景]|用于|面向|适用[于范围])|"
                  r"(?:为|向)[^，,。；;]{1,22}(?:客户|终端厂商)|"
                  r"(?:市场|行业)(?:规模|需求)|产品用途|典型场景|下游(?:领域|行业)|"
                  r"研发(?:中|阶段|规划)|拟(?:从事|推出|提供|发布)|即将|预计")
PROPOSAL = re.compile(r"不再|尚未|尚不|并未|没有|拟(?:从事|推出|布局|提供|发布)|"
                      r"计划(?:从事|推出|布局|提供|发布)|正在研发|处于研发|"
                      r"(?:测试|工程)样品|申请专利|未来(?:拟|将)|拟募投|建设规划")
PREDICATE = (r"(?:自成立以来|一直以来|长期以来|一贯|一直|目前|始终|主要|长期|持续|"
             r"致力于|专注于|致力于成为){0,4}"
             r"(?:主营业务(?:系|是|为|包括)|主要业务(?:是|为|包括|涉及)|业务(?:包括|涵盖)|"
             r"(?:主要|主营|核心)产品(?:为|是|有|包括|涵盖)|产品(?:主要)?包括|"
             r"主要从事|从事|专注于|主要经营|提供|销售|自主研发)")
CLOSE_SUPPLY = re.compile(r"(?:供货商|供应商|提供商|制造商|生产商|运营商)")
PRODUCTS = re.compile(r"(?:主要产品(?:与服务|及服务)?(?:包括|有|为)|"
                      r"(?:公司|本集团)(?:的)?产品线(?:主要)?(?:包括|为)|"
                      r"[\u4e00-\u9fa5A-Za-z]{0,12}产品(?:线)?(?:主要包括|包括)|"
                      r"[有无]源产品主要包括|公司业务主要涵盖)(?P<tail>.+)")
SENTENCE = re.compile(r"[^。！？；;]+")
TAXONOMY = {key: (re.compile(text, re.IGNORECASE), re.compile(row, re.IGNORECASE))
            for key, (_, _, text, row) in BUSINESSES.items()}
ASSERTIONS = {symbol: {key: re.compile(pattern) for key, pattern in values.items()}
              for symbol, values in ISSUER_ASSERTIONS.items()}
RULE_PRIORITY = {"explicit_business_statement": 0, "revenue_product_row": 1, "reviewed_issuer_pattern": 2}


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def cleaned_path(parent: Path, relative: str) -> Path:
    parent = parent.resolve()
    path = (parent / relative).resolve()
    if not path.is_relative_to(parent):
        raise ValueError(f"prepared file escapes corpus batch: {relative}")
    return path


def row_categories(label):
    label = compact(label)
    return [key for key, (_, pattern) in TAXONOMY.items() if pattern.fullmatch(label)]


def own_categories(sentence, issuer, allowed):
    text = compact(sentence)
    if re.search(r"上述头部科技品牌|同行产品|友商产品|下游厂商产品|不直接销售", text):
        return []
    subject = rf"(?<![子控股合资投资客户])(?:本公司|本集团|{re.escape(issuer)}|公司)(?:的)?"
    match = re.search(subject + PREDICATE, text)
    if match:
        tail = text[match.end():]
    else:
        match = PRODUCTS.search(text)
        if match:
            tail = match["tail"]
        else:
            match = re.search(subject + r"(?:是|系|为)(?:一家)?", text)
            if not match:
                return []
            end = CLOSE_SUPPLY.search(text, match.end(), min(len(text), match.end() + 42))
            if not end:
                return []
            tail = text[match.end():end.start()]
    if re.search(r"(?:子公司|控股公司|主要客户|同行|合作伙伴|其他公司|可比公司|市场)", text[:match.start()]):
        return []
    if PROPOSAL.search(tail) or re.search(r"(?:客户的|子公司的|外购|采购|委托|主要竞争对手)", tail[:40]):
        return []
    tail = STOP.split(tail, maxsplit=1)[0][:190]
    tail = re.sub(r"(?:芯片)?封装(?:测试)?设备|(?:AI)?服务器(?:平台|用芯片|电源|机房|市场|行业|用CPU|芯片|模组)|"
                  r"CPU(?:的台式机|成本|平台)|(?:云|边缘)计算设备中", "", tail)
    return [key for key, (pattern, _) in TAXONOMY.items() if key in allowed and pattern.search(tail)]


def candidates(pages, issuer, symbol):
    """Yield category, PDF page, literal excerpt, and extraction rule."""
    introduction_until = 0
    previous_page = ""
    allowed = set(ISSUER_VOCABULARY.get(symbol, "").split())
    assertions = ASSERTIONS.get(symbol, {})
    front_pages = min(len(pages), max(36, len(pages) // 2))
    for page, raw in pages[:front_pages]:
        lines = raw.splitlines(keepends=True)
        analysis_start = 0
        analysis_end = len(raw)
        narrative = page <= introduction_until
        offset = 0
        for index, line in enumerate(lines):
            normalized = compact(line)
            if START.fullmatch(normalized):
                narrative = True
                analysis_start = offset + len(line)
                introduction_until = page + 4
            elif narrative and END.match(normalized):
                analysis_end = offset
                introduction_until = 0
                break
            offset += len(line)
        if narrative:
            for sentence in SENTENCE.finditer(raw[analysis_start:analysis_end]):
                quote = sentence.group().strip()
                if 12 <= len(quote) <= 380:
                    for category in own_categories(quote, issuer, allowed):
                        yield category, page, quote, "explicit_business_statement"
        if assertions and 5 <= page <= 34:
            for sentence in SENTENCE.finditer(raw):
                quote = sentence.group().strip()
                if 12 <= len(quote) <= 420:
                    text = compact(quote)
                    if PROPOSAL.search(text):
                        continue
                    for category, pattern in assertions.items():
                        if pattern.search(text):
                            yield category, page, quote, "reviewed_issuer_pattern"
        for index, line in enumerate(lines):
            if not TABLE.fullmatch(compact(line)):
                continue
            context = compact(previous_page[-450:] + "".join(lines[max(0, index - 32):index + 9]))
            if "营业收入" not in context or "成本构成项目" in context:
                continue
            for entry in lines[index + 1:index + 33]:
                label = compact(entry)
                if TABLE_END.match(label):
                    break
                row = ROW.match(entry)
                current = row["current"].replace(",", "") if row else ""
                if re.fullmatch(r"\d+(?:\.\d+)?", current) and float(current) > 0:
                    for category in row_categories(row["label"]):
                        if category not in allowed:
                            continue
                        yield category, page, entry.strip(), "revenue_product_row"
        previous_page = raw


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def checked_pages(root, report):
    pages = [(row["page"], row["text"]) for row in read_jsonl(cleaned_path(root, report["pages_file"]))]
    if [number for number, _ in pages] != list(range(1, report["pages"] + 1)):
        raise ValueError(f"prepared page ordering mismatch: {report['id']}")
    body = "\n\n".join(text.strip() for _, text in pages).strip()
    if hashlib.sha256(body.encode("utf-8")).hexdigest() != report["text_sha256"]:
        raise ValueError(f"prepared text hash mismatch: {report['id']}")
    # The course archive carries the verified pages without a second copy of the text.
    if report["text_file"] is not None:
        if cleaned_path(root, report["text_file"]).read_text(encoding="utf-8") != body:
            raise ValueError(f"prepared pages differ from text: {report['id']}")
    return pages


def build_payload(universe_path, corpus_root):
    companies = {r["symbol"]: {"symbol": r["symbol"], "name": r["name"]}
                 for r in json.loads(universe_path.read_text(encoding="utf-8"))["securities"] if r["market"] == "A"}
    reports = {}
    for directory in sorted(corpus_root.iterdir()):
        if not (directory / "documents.jsonl").is_file():
            continue
        for row in read_jsonl(directory / "documents.jsonl"):
            if (row.get("symbol") not in companies or not row.get("complete") or
                    row.get("version_status") not in ARCHIVE_TYPES):
                continue
            url = urlsplit(row["url"])
            if url.scheme not in {"http", "https"} or url.hostname != "static.cninfo.com.cn":
                continue
            published = date.fromisoformat(row["published_at"][:10]).isoformat()
            available = date.fromisoformat(row["available_at"]).isoformat()
            if available < published:
                raise ValueError(f"source dated before publication: {row['id']}")
            reports.setdefault(row["pdf_sha256"], (directory, row))
    records, observations = [], []
    for directory, report in sorted(reports.values(), key=lambda pair: (pair[1]["available_at"], pair[1]["id"])):
        issuer = companies[report["symbol"]]
        pages = checked_pages(directory, report)
        matches = {}
        for category, page, quote, rule in candidates(pages, issuer["name"], report["symbol"]):
            # One strongest observation per original report and category.
            old = matches.get(category)
            if old is None or RULE_PRIORITY[rule] > RULE_PRIORITY[old["method"]]:
                matches[category] = {"symbol": report["symbol"], "category_id": category,
                                     "available_at": report["available_at"], "source_id": report["id"],
                                     "page": page, "quote": quote, "url": report["url"].split("#", 1)[0] + f"#page={page}",
                                     "method": rule}
        if matches:
            observations.extend(matches[key] for key in sorted(matches))
            records.append({key: report[key] for key in (
                "id", "symbol", "title", "url", "published_at", "available_at",
                "version_status", "pdf_sha256", "text_sha256")})
    return {
        "schema_version": SCHEMA_VERSION,
        "evidence_days": EVIDENCE_DAYS,
        "companies": list(companies.values()),
        "categories": [{"id": key, "label": item[0], "group": item[1], "group_label": GROUPS[item[1]]}
                       for key, item in BUSINESSES.items()],
        "reports": records, "observations": observations,
        "stats": {"input_reports": len(reports), "used_reports": len(records),
                  "companies_with_evidence": len({o["symbol"] for o in observations}),
                  "distinct_relationships": len({(o["symbol"], o["category_id"]) for o in observations}),
                  "dated_observations": len(observations),
                  "observations_by_year": dict(sorted(Counter(o["available_at"][:4] for o in observations).items())),
                  "observations_by_rule": dict(Counter(o["method"] for o in observations))},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT / ".fingraph" / "corpus")
    parser.add_argument("--universe", type=Path, default=ROOT / "data" / "universe.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "final_graph" / "graph.json")
    args = parser.parse_args()
    payload = build_payload(args.universe, args.corpus)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(payload["stats"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
