"""Bounded, point-in-time graph reads shared by stdio MCP and browser chat."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel

from ai_atlas import atlas

Scope = Literal["all", "a_pool", "a_reference", "hk_reference", "unmapped"]
SCOPES = ("all", "a_pool", "a_reference", "hk_reference", "unmapped")
BOUNDARY = ("仅查询归档中研究日已可见的主体→业务/产品关系；未命中不等于不存在。"
            "发布、适配和业务披露不能当作订单、营收或预测。池外不参与预测。")
_MIXED = re.compile(r"[^\w]+|_", re.UNICODE)


class Evidence(BaseModel):
    evidence_id: str
    company: str
    symbol: str | None
    scope: Scope
    relation: str
    target: str
    available_at: str
    title: str
    quote: str
    url: str
    page: int | None
    source_kind: Literal["exchange_filing", "first_party_page"]


class IndustryResult(BaseModel):
    as_of: str
    status: Literal["matched", "not_found", "archive_unavailable"]
    total: int
    rows: list[Evidence]
    boundary: str = BOUNDARY


def _norm(value: str) -> str:
    return _MIXED.sub("", unicodedata.normalize("NFKC", value).casefold())


def _date(value: str) -> str:
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("必须使用 YYYY-MM-DD")
    return value


def _rows(data_dir: Path, cutoff: str) -> list[Evidence] | None:
    if not (data_dir / "ai_atlas/references.json").is_file():
        return None
    rows = {}
    for company in atlas(data_dir, cutoff)["companies"]:
        for edge in company["edges"]:
            parts = urlsplit(edge["url"])
            page = parse_qs(parts.fragment).get("page", [""])[0]
            key = [company["symbol"] or company["name"], edge["relation"], edge["target"],
                   edge["available_at"], edge["url"], edge["quote"]]
            evidence_id = "industry:" + hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:24]
            exchange = parts.hostname in {"static.cninfo.com.cn", "www.hkexnews.hk", "www1.hkexnews.hk",
                                          "www.sse.com.cn"}
            kind = "exchange_filing" if exchange else "first_party_page"
            rows[evidence_id] = Evidence(
                evidence_id=evidence_id, company=company["name"], symbol=company["symbol"], scope=company["scope"],
                relation=edge["relation"], target=edge["target"], available_at=edge["available_at"],
                title=edge.get("title") or company["name"] + (" · 原始披露" if exchange else " · 官方来源"),
                quote=edge["quote"], url=edge["url"], page=int(page) if re.fullmatch(r"[1-9]\d{0,4}", page) else None,
                source_kind=kind)
    return list(rows.values())


def _result(cutoff, rows, limit):
    status = "archive_unavailable" if rows is None else "matched" if rows else "not_found"
    return IndustryResult(as_of=cutoff, status=status, total=len(rows or []), rows=(rows or [])[:limit])


def search(data_dir: Path, as_of: str, ceiling: str, query: str, scope: Scope = "all",
           relation: str = "", limit: int = 8) -> IndustryResult:
    cutoff = _date(as_of)
    if (cutoff > _date(ceiling) or not isinstance(query, str) or not 1 <= len(query) <= 80
            or not _norm(query) or scope not in SCOPES or not isinstance(relation, str)
            or len(relation) > 20 or (relation and not _norm(relation))
            or type(limit) is not int or not 1 <= limit <= 12):
        raise ValueError("研究日期、关键词、范围、关系或返回数量无效")
    rows = _rows(data_dir, cutoff)
    if rows is None:
        return _result(cutoff, None, limit)
    keyword = _norm(query)
    matches = []
    for row in rows:
        if scope != "all" and row.scope != scope or relation and _norm(row.relation) != _norm(relation):
            continue
        fields = [_norm(row.company), _norm(row.symbol or ""), _norm((row.symbol or "").split(".")[0]),
                  _norm(row.target)]
        rank = 0 if keyword in fields else 1 if any(keyword in s for s in fields) else None
        if rank is not None:
            matches.append((rank, row))
    # Stable secondary order on ties; newest visible evidence first within a rank.
    matches.sort(key=lambda match: (match[0], -date.fromisoformat(match[1].available_at).toordinal(),
                                    match[1].company, match[1].evidence_id))
    return _result(cutoff, [row for _, row in matches], limit)


def read(data_dir: Path, as_of: str, ceiling: str, evidence_id: str) -> IndustryResult:
    cutoff = _date(as_of)
    if (cutoff > _date(ceiling) or not isinstance(evidence_id, str)
            or not re.fullmatch(r"industry:[0-9a-f]{24}", evidence_id)):
        raise ValueError("研究日期或证据编号无效")
    rows = _rows(data_dir, cutoff)
    return _result(cutoff, None if rows is None else [r for r in rows if r.evidence_id == evidence_id], 1)
