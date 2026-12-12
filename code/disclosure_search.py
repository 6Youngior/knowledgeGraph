"""Local, bounded, point-in-time lexical retrieval of unmodeled filing evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Literal

from pydantic import BaseModel, Field

from audit_disclosure_retrieval import ranked, tokens
from industry_evidence import Disclosure, _date

INDEX = Path("runtime/disclosure_pages.json")
SPEC = Path("ai_atlas/disclosure_retrieval_audit.json")
BOUNDARY = ("仅检索已在本机建索引、且研究日可见的少量公告。命中是原文片段，不是图谱关系或事实判定；"
            "计划与已发生金额须分开核对。未找到不等于未披露。")
SYMBOL = r"(?:6\d{5}\.SH|[03]\d{5}\.SZ)"
DOCUMENT = r"[0-9]{10}\.[Pp][Dd][Ff]"


class FilingHit(BaseModel):
    company: str
    symbol: str
    title: str
    published_on: str
    available_at: str
    report_type: str
    document: str
    source_kind: Literal["exchange_filing"] = "exchange_filing"
    page: int
    url: str
    quote: str


class FilingSearch(BaseModel):
    as_of: str
    status: Literal["matched", "not_found", "archive_unavailable", "no_visible_documents"]
    visible_documents: int = 0
    searched_pages: int = 0
    rows: list[FilingHit] = Field(default_factory=list)
    boundary: str = BOUNDARY


def manifest(data_dir):
    known = json.loads((data_dir / SPEC).read_bytes())["documents"]
    catalog = {}
    for raw in json.loads((data_dir / "ai_atlas/disclosures.json").read_bytes()):
        item = Disclosure.model_validate(raw)
        if item.document not in known:
            continue
        proof = known[item.document]
        if item.available_at != proof["available"] or item.symbol != proof["symbol"]:
            raise ValueError("公告索引与档案元数据不一致")
        old = catalog.setdefault(item.document, (item, proof))
        if (old[0].company, old[0].title, old[0].report_type) != (item.company, item.title, item.report_type):
            raise ValueError("同份公告元数据冲突")
    if catalog.keys() != known.keys():
        raise ValueError("部分公告没有来源元数据")
    return catalog


def build(data_dir: Path, pdf_dir: Path) -> int:
    """Create an opt-in local index from the audited PDFs, not from unverified excerpts."""
    documents = {}
    for name, (_, proof) in manifest(data_dir).items():
        pdf = pdf_dir / name
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if digest != proof["sha256"]:
            raise ValueError(f"原始公告哈希不符：{name}")
        body = subprocess.check_output(["pdftotext", "-layout", "-enc", "UTF-8", str(pdf.resolve()), "-"],
                                       timeout=60).decode("utf-8")
        pages = body.rstrip("\f\n").split("\f")
        if len(pages) != proof["pages"] or not any(page.strip() for page in pages):
            raise ValueError(f"公告提取页数或文本异常：{name}")
        documents[name] = {"sha256": digest, "pages": pages}
    out = data_dir / INDEX
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=out.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump({"version": 1, "documents": documents}, handle, ensure_ascii=False, sort_keys=True)
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(out)
    finally:
        temp.unlink(missing_ok=True)
    return sum(len(row["pages"]) for row in documents.values())


def _excerpt(query: str, text: str) -> str:
    # Keep a whole paragraph if short enough so figures retain labels and units.
    pieces = {}
    for block in re.split(r"\n[ \t]*\n|\n(?= {2,}\S)", text):
        # pdftotext inserts soft line breaks within a paragraph.
        plain = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", block)
        plain = " ".join(plain.split())
        if plain:
            end = max(0, len(plain) - 208)
            starts = (*range(0, end, 140), end)
            for start in starts:
                window = plain[start:start + 208]
                if start:
                    window = "…" + window
                if start + 208 < len(plain):
                    window += "…"
                pieces[len(pieces)] = window
    wanted = {token for token in tokens(query) if len(token) > 1}
    if wanted:
        pieces = {key: window for key, window in pieces.items() if wanted.intersection(tokens(window))}
    positions = ranked(query, pieces)
    return pieces[positions[0]] if positions else ""


def search(data_dir: Path, as_of: str, ceiling: str, symbol: str, query: str,
           document: str = "", limit: int = 3) -> FilingSearch:
    day = _date(as_of)
    if (day > _date(ceiling) or not isinstance(symbol, str) or not re.fullmatch(SYMBOL, symbol)
            or not isinstance(query, str) or not 1 <= len(query) <= 80 or not any(c.isalnum() for c in query)
            or not isinstance(document, str) or (document and not re.fullmatch(DOCUMENT, document))
            or type(limit) is not int or not 1 <= limit <= 5):
        raise ValueError("研究日、证券代码、公告文件名、关键词或返回数量无效")
    index = data_dir / INDEX
    if not index.is_file():
        return FilingSearch(as_of=day, status="archive_unavailable")
    if index.stat().st_size > 5_000_000:
        raise ValueError("本地公告索引超过大小限制")
    payload = json.loads(index.read_bytes())
    catalog = manifest(data_dir)
    if payload.get("version") != 1 or payload["documents"].keys() != catalog.keys():
        raise ValueError("本地公告索引版本或范围不符，请重建")
    corpus = {}
    visible = 0
    for name, (meta, proof) in catalog.items():
        if meta.available_at > day or meta.symbol != symbol or (document and document.casefold() != name.casefold()):
            continue
        row = payload["documents"][name]
        pages = row["pages"]
        if (row["sha256"] != proof["sha256"] or not isinstance(pages, list) or len(pages) != proof["pages"]
                or any(not isinstance(body, str) or len(body) > 20_000 for body in pages)):
            raise ValueError("本地公告索引不符，请重建")
        visible += 1
        corpus.update({(name, i): body for i, body in enumerate(pages, 1) if body.strip()})
    if not visible:
        return FilingSearch(as_of=day, status="no_visible_documents")
    hits = []
    for name, page in ranked(query, corpus):
        quote = _excerpt(query, corpus[(name, page)])
        if not quote:
            continue
        meta = catalog[name][0]
        hits.append(FilingHit(company=meta.company, symbol=symbol, title=meta.title, published_on=meta.published_on,
                              available_at=meta.available_at, report_type=meta.report_type, document=name, page=page,
                              url=f"https://static.cninfo.com.cn/finalpage/{meta.published_on}/{name}#page={page}",
                              quote=quote))
        if len(hits) == limit:
            break
    return FilingSearch(as_of=day, status="matched" if hits else "not_found", visible_documents=visible,
                        searched_pages=len(corpus), rows=hits)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, required=True)
    options = parser.parse_args()
    print(f"已写入本地索引：{build(Path(__file__).resolve().parents[1] / 'data', options.pdf_dir)} 页。")
