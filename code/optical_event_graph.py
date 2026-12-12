"""Offline, dated edges between issuers and product roles. No customer edges."""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SHANGHAI = timezone(timedelta(hours=8))
ROLES = {"module": "光模块整件", "assembly": "光模块代工服务",
         "component": "光器件及零组件", "chip": "光芯片",
         "research": "仅研发线索", "unknown": "分组证据不足"}
KNOWN = {"module", "assembly", "component", "chip"}
MAX_AGE_DAYS = 550


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _date(value):
    if type(value) is date:
        return value
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("请使用 YYYY-MM-DD 格式的上海日期")
    return date.fromisoformat(value)


def events(data_dir=DATA):
    """Complete registry, not an as-of filtered public response."""
    result = []
    for record in _load(Path(data_dir) / "optical_events/events.json"):
        ts = datetime.fromisoformat(record["published_at"])
        local = ts.astimezone(SHANGHAI) if ts.tzinfo else None
        if (not local or local.strftime("%H:%M") >= "09:30"
                or not record["source_url"].startswith(
                    "https://www.globenewswire.com/news-release/" + ts.strftime("%Y/%m/%d/"))
                or any(e["event_id"] == record["event_id"] for e in result)):
            raise ValueError("事件须有唯一编号、发稿时间和对应日期原文，且在上海开盘前")
        result.append(dict(record, event_date=local.date().isoformat(),
                           published_at_shanghai=local.isoformat(timespec="minutes"),
                           publisher="Coherent Corp. / GlobeNewswire"))
    return sorted(result, key=lambda e: e["published_at_shanghai"])


def classify(as_of, data_dir=DATA):
    """One primary grouping per issuer; never interpret unknown as a negative."""
    day, root = _date(as_of), Path(data_dir)
    pool = {x["code"] + (".SH" if x["exchange"] == "SSE" else ".SZ"): x["name"]
            for x in _load(root / "universe.json")["securities"]
            if x["segment"] == "光互联" and x["market"] == "A"}
    with (root / "corpus/documents.jsonl").open(encoding="utf-8") as stream:
        docs = {r["id"]: r for r in map(json.loads, stream) if r["symbol"] in pool}
    latest = {}
    seen = set()
    for edge in _load(root / "optical_events/relations.json"):
        d = _date(edge["available_at"])
        if d > day:
            continue
        sym, role = edge["symbol"], edge["role"]
        doc = docs.get(edge["source_id"])
        if (not doc or doc["symbol"] != sym or doc["version_status"] != "original_filing"
                or not doc["complete"] or _date(doc["available_at"]) != d
                or _date(doc["published_at"]) > d or role not in ROLES or (sym, d) in seen
                or not doc["url"].startswith("https://static.cninfo.com.cn/finalpage/")
                or not edge["evidence"]):
            raise ValueError("光互联关系与原始披露不匹配或重复")
        seen.add((sym, d))
        evidence = []
        for item in edge["evidence"]:
            page = item["page"]
            if type(page) is not int or not 1 <= page <= doc["pages"] or not item["quote"].strip():
                raise ValueError("缺少有效原文或页码")
            evidence.append(dict(page=page, quote=item["quote"], title=doc["title"],
                                 available_at=d.isoformat(), source_id=doc["id"],
                                 source_url=f'{doc["url"]}#page={page}', pdf_sha256=doc["pdf_sha256"]))
        if sym not in latest or d > latest[sym][0]:
            latest[sym] = d, role, evidence

    rows = []
    for sym, name in sorted(pool.items()):
        d, role, evidence = latest.get(sym, (None, "unknown", []))
        age = (day - d).days if d else None
        reason = ROLES[role]
        if d is None:
            reason = "截至当日未收录可用披露"
        elif age > MAX_AGE_DAYS:
            role, reason, evidence = "unknown", "上次复核披露已超过 550 天", []
        elif role == "unknown":
            reason = "无法分清光模块整件业务与器件口径，排除于两组之外"
        rows.append(dict(symbol=sym, company=name, role=role, role_label=ROLES[role],
                         known=role in KNOWN, reason=reason, evidence=evidence, age_days=age))
    return rows


def optical_event(event_id, as_of, data_dir=DATA):
    """Public snapshot as of Shanghai end of day. Freeze roles before release."""
    day = _date(as_of).isoformat()
    event = next((e for e in events(data_dir) if e["event_id"] == event_id
                  and e["event_date"] <= day), None)
    if event is None:
        raise ValueError("截至查询日未收录该事件")
    cal = _load(Path(data_dir) / "final_forecast/history.json")["calendar"]
    when = event["event_date"]
    if when not in cal or not any(t < when for t in cal):
        raise ValueError("事件未匹配可核验的交易日或前一交易日")
    prior = max(t for t in cal if t < when)
    rows = classify(prior, data_dir)
    n = sum(r["known"] for r in rows)
    return dict(event=event, as_of=day, prior_session=prior, companies=rows,
                coverage=dict(total=len(rows), known=n, unclassified=len(rows)-n,
                              by_role=dict(Counter(r["role"] for r in rows))),
                limitations=[
                    "光互联固定样本池为事后整理；披露按日计，取事件前一交易日及以前复核的最近一份，超过 550 天不分组。",
                    "角色仅表示披露的产品或服务，不代表业务占比、客户关系、订单或受益；分组不明不等于没有业务。",
                    "四次同一海外公司的例行披露是描述性案例，不能识别独立冲击、意外程度或因果效应。"])
