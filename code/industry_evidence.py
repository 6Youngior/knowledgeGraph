"""Bounded, point-in-time graph reads shared by stdio MCP and browser chat."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_atlas import atlas
from final_graph import GraphHistory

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
    published_on: str | None = None
    report_type: str | None = None
    claim_scope: Literal["company", "product"] | None = None
    statement: Literal["reported", "outlook"] | None = None
    meaning: str | None = None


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


class Disclosure(BaseModel):
    """Curated, short, page-level first-party excerpts, not web search output."""
    model_config = ConfigDict(extra="forbid", strict=True)
    company: str = Field(min_length=1, max_length=48)
    symbol: str = Field(pattern=r"^(?:6\d{5}\.SH|[03]\d{5}\.SZ)$")
    target: str = Field(min_length=1, max_length=72)
    relation: Literal["样品验证", "量产出货", "持续放量", "大规模放量", "取得订单", "在手订单", "预计批量出货"]
    claim_scope: Literal["company", "product"]
    statement: Literal["reported", "outlook"]
    published_on: str
    document: str = Field(pattern=r"^[0-9]{10}\.[Pp][Dd][Ff]$")
    page: int = Field(ge=1, le=2000)
    report_type: Literal["投资者关系记录", "自愿披露公告", "交易所问询回复"]
    title: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=1, max_length=120)
    meaning: str = Field(min_length=1, max_length=180)

    @model_validator(mode="after")
    def check_claim(self):
        _date(self.published_on)
        if (self.statement == "outlook") != self.relation.startswith("预计"):
            raise ValueError("展望不能当作已发生")
        if self.claim_scope == "company":
            if self.target != "公司总体订单" or self.relation not in {"取得订单", "在手订单"}:
                raise ValueError("整体订单不能指向某个产品")
        elif self.target == "公司总体订单" or self.relation in {"取得订单", "在手订单"}:
            raise ValueError("本批来源未单独披露产品级订单")
        return self

    @property
    def available_at(self):
        # CNINFO dates alone do not prove disclosure by market close.
        return (date.fromisoformat(self.published_on) + timedelta(days=1)).isoformat()

    def as_evidence(self, pool):
        url = f"https://static.cninfo.com.cn/finalpage/{self.published_on}/{self.document}#page={self.page}"
        key = [self.symbol, self.relation, self.target, self.available_at, url, self.quote]
        evidence_id = "industry:" + hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:24]
        return Evidence(evidence_id=evidence_id, company=self.company, symbol=self.symbol,
                        scope="a_pool" if self.symbol in pool else "a_reference",
                        source_kind="exchange_filing", url=url, available_at=self.available_at,
                        **self.model_dump(exclude={"symbol", "company", "document"}))


def _disclosures(data_dir, cutoff):
    path = data_dir / "ai_atlas/disclosures.json"
    if not path.is_file():
        return []
    records = [Disclosure.model_validate(raw) for raw in json.loads(path.read_bytes())]
    pool = GraphHistory.for_peer_research(data_dir).companies
    for record in records:
        if record.symbol in pool and record.company != pool[record.symbol]["name"]:
            raise ValueError("公告证券简称与固定研究池不一致")
    return [record.as_evidence(pool) for record in records if record.available_at <= cutoff]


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
    return list(rows.values()) + _disclosures(data_dir, cutoff)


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
