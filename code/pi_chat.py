"""Local browser transport to the actual FinGraghAgent Pi process."""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import re
from math import isfinite
import secrets
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field
from final_graph import EVIDENCE_DAYS, GraphHistory
from research_tools import CHINA
from research_chat import DatedRequest, compose_answer, local_request
from research_artifacts import chart, views
import research_prices
import pi_today_search

CHART_MARKER = re.compile(r"(?m)^[ \t]*\[\[图表:([a-z_]{1,48})\]\][ \t]*$")
SESSION_TTL = 900
MAX_SESSIONS = 3
SESSION_ENDED = {"X-Fin-Session": "ended"}


class Prompt(DatedRequest):
    mode: Literal["research", "latest", "today"] = "research"
    model_selector: str | None = Field(default=None, pattern=r"^[0-9a-f]{20}$")
    question: str = Field(min_length=1, max_length=1500)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{32}$")


@dataclass
class Session:
    worker: object
    as_of: str
    touched: float
    turns: int = 0
    mode: str = "research"
    model_selector: str | None = None


def ceiling() -> str:
    today = datetime.now(CHINA).date()
    return min(today, date.fromisoformat(os.getenv("FINGRAPH_AS_OF") or today.isoformat())).isoformat()


def authority(event, day):
    """Turn typed outputs from known Pi tools into chart only; never rerun a tool."""
    name, data = event.get("name"), event.get("data")
    if not isinstance(data, dict):
        return []
    result_date = data.get("as_of")
    if not isinstance(result_date, str) or result_date > day:
        return []
    try:
        if name == "historical_market_context":
            dates = data["dates"]
            if not dates or len(dates) > 61 or dates != sorted(set(dates)) or dates[-1] > day:
                return []
            return list(views("market_history", {}, data))
        if name == "live_forecast":
            price_date = data.get("price_as_of")
            if (data.get("status") not in {"ok", "partial"} or not isinstance(price_date, str)
                    or date.fromisoformat(price_date).isoformat() != price_date
                    or price_date > result_date):
                return []
            def five_points(series):
                return (isinstance(series, list) and len(series) == 5
                        and all(type(x) in (float, int) and isfinite(x) for x in series))
            series = []
            for row in data["predictions"][:6]:
                label, prices, peers = row["name"], row["price_only_forecast_pct"], row.get("forecast_pct")
                if not isinstance(label, str) or not label or not five_points(prices):
                    continue
                series.append((label[:80] + " · 仅收盘价", prices))
                if five_points(peers):
                    series.append((label[:80] + " · 收盘价＋图谱", peers))
            if series:
                return [chart("line", "按需计算 · 五日累计预测", [f"T+{i}" for i in range(1, 6)],
                              series, "%", f"研究日 {result_date} · 行情至 {price_date} · 相对基准收盘，不是实际涨跌")]
        if name == "live_backtest":
            dates = data.get("dates")
            if (data.get("status") != "ok" or not isinstance(dates, list)
                    or not 2 <= len(dates) <= 25 or dates != sorted(set(dates))
                    or any(date.fromisoformat(d).isoformat() != d or d > result_date for d in dates)):
                return []
            series = []
            for key, label in (("with_graph", "收盘价＋图谱"), ("price_only", "仅收盘价"),
                               ("equal_weight", "同池等权")):
                nav = data["results"][key]["nav"]
                if (not isinstance(nav, list) or len(nav) != len(dates) or nav[0] != 1
                        or not all(type(x) in (float, int) and isfinite(x) and x >= 0 for x in nav)):
                    return []
                series.append((label, [round((x - 1) * 100, 6) for x in nav]))
            return [chart("line", "按需回测 · 累计净收益", dates, series, "%",
                          f"研究日 {result_date} · 按结算窗口累计 · 历史模拟")]
        if name == "five_day_forecast":
            rows = [{
                "name": row["name"], "graph_5d_pct": row["with_graph_5d_pct"],
                "price_volume_5d_pct": row["price_only_5d_pct"],
                "graph_path_pct": row["forecast_pct"],
                "price_volume_path_pct": row["price_volume_forecast_pct"],
            } for row in data["predictions"][:6] if len(row.get("forecast_pct") or []) == 5
                and len(row.get("price_volume_forecast_pct") or []) == 5]
            if rows:
                normalized = {"rows": rows, "basis": f"研究日 {result_date} 收盘后归档 · 不是实际行情或涨跌概率"}
                return list(views("compare_forecast", {"include_path": True}, normalized))
    except (TypeError, ValueError, IndexError, KeyError):
        pass
    return []


def sources(event, day):
    data = event.get("data")
    if not isinstance(data, dict):
        return []
    if event["name"] in {"historical_business_context", "stock_outlook"}:
        rows = [{**r.get("evidence", {}), "symbol": r.get("symbol"), "quote": r.get("quote")}
                for r in (data.get("relationships") or data.get("business_evidence") or [])[:60]
                if isinstance(r, dict) and isinstance(r.get("evidence"), dict)]
    elif event["name"] in {"search_industry_evidence", "read_industry_evidence", "search_disclosure_pages"}:
        rows = data.get("rows", [])
    elif event["name"] == "live_forecast":
        rows = data.get("evidence", [])
    elif event["name"] == "industry_chain":
        rows = [*data.get("direct", []), *(ref for path in data.get("paths", [])
                if isinstance(path, dict) for ref in path.get("evidence", []))]
    elif event["name"] == "business_peers":
        rows = list(data.get("target_evidence", []))
        for peer in data.get("peers", []):
            if not isinstance(peer, dict):
                continue
            for shared in peer.get("shared", []):
                if isinstance(shared, dict):
                    rows.extend(shared.get(k) for k in ("target_evidence", "peer_evidence"))
    elif event["name"] == "sector_connections":
        rows = data.get("sources", [])
    elif event["name"] == "market_events":
        rows = data.get("events", [])
    elif event["name"] == "sector_rotation":
        rows = [r.get("filing") for r in data.get("members", []) if isinstance(r, dict)]
    else:
        return []
    return [r for r in rows[:60] if isinstance(r, dict) and isinstance(r.get("url"), str)
            and urlsplit(r["url"]).scheme == "https" and isinstance(r.get("available_at"), str)
            and r["available_at"] <= day and all(not r.get(k) or
                (isinstance(r[k], str) and r[k] <= day) for k in ("published_on", "day"))]


FIGURE_TOOLS = {"live_forecast", "live_backtest", "historical_market_context", "five_day_forecast"}


def _status(event, day):
    """Separate protocol success from a usable observation."""
    if not event.get("ok"):
        return "failed"
    data = event.get("data")
    if isinstance(data, list):
        return "ok" if data else "not_found"
    if not isinstance(data, dict) or not data:
        return "not_found"
    for field in ("as_of", "price_as_of"):
        value = data.get(field)
        if value is not None:
            try:
                if date.fromisoformat(value).isoformat() != value or value > day:
                    return "invalid_date"
            except (ValueError, TypeError):
                return "invalid_date"
    status = data.get("status")
    if event.get("name") == "web_search":
        if status == "empty":
            return "not_found"
        return "ok" if pi_today_search.web_sources(data, day) else "search_unavailable"
    if status in ("not_found", "archive_unavailable", "no_visible_documents", "unavailable"):
        return status
    if data.get("found") is False or data.get("predictions") == []:
        return "not_found"
    if status in ("partial", "stale") or data.get("full_calendar") is False:
        return "partial"
    return "ok"


def _summary(name, data, figures):
    """Bounded facts from dated tool outputs only; never echo arguments or RPC records."""
    if not isinstance(data, dict):
        return ""
    if name == "live_forecast" and figures:
        lines = []
        for row in data["predictions"][:6]:
            peers = [p[:20] for p in row.get("peer_names", []) if isinstance(p, str)]
            value = next((s["values"][-1] for s in figures[0]["series"]
                          if s["name"] == row["name"] + " · 收盘价＋图谱"), None)
            if value is not None:
                peer_note = "（同行：" + "、".join(peers[:4]) + ("等" if len(peers) > 4 else "") + "）" if peers else ""
                lines.append(f"{row['name']} {value:+.2f}%" + peer_note)
        return "；".join(lines)[:280]
    if name == "live_backtest" and figures:
        rules = data.get("rules") or {}
        if all(type(rules.get(k)) is int for k in ("lookback", "top_k", "cost_bps")):
            return f"{rules['lookback']} 个交易日 · 每期前 {rules['top_k']} 名 · 单边 {rules['cost_bps']} 基点"
    if name == "historical_market_context" and figures:
        dates = data["dates"]
        return f"{dates[0]} 至 {dates[-1]} · {len(dates)} 个收盘日"
    if name in ("business_peers", "market_events", "industry_chain"):
        count = data.get("direct_total" if name == "industry_chain" else "total")
        if type(count) is int:
            return f"{count} " + {"business_peers": "家同行", "market_events": "条事件",
                                  "industry_chain": "条直接关系"}[name]
    if isinstance(data.get("rows"), list):
        return f"本次返回 {len(data['rows'])} 条记录"
    return ""


def _receipts(events, day):
    calls = [e for e in events if e.get("type") == "tool_end"]
    warnings = ["本轮仅保留最近 24 次工具记录。"] if len(calls) > 24 else []
    calls = calls[-24:]
    latest = {e["name"]: i for i, e in enumerate(calls)}
    artifacts, evidence, tools, details, subjects = [], [], [], [], []
    for i, event in enumerate(calls):
        name, data = event["name"], event.get("data")
        state = _status(event, day)
        valid = state in ("ok", "partial")
        tools.append({"name": name, "ok": valid})
        detail = {"status": state}
        details.append(detail)
        if name == "web_search" and valid:
            hits = pi_today_search.web_sources(data, day)
            detail["web_sources"] = hits
            detail["summary"] = f"{len(hits)} 条未核验的公开搜索线索"
            continue
        # A marker identifies a tool, not a call. Retain earlier parameters
        # in the trace, but never promote an older chart after a failed retry.
        prior = name in FIGURE_TOOLS and latest[name] != i
        if prior:
            detail["superseded"] = True
        if state in ("partial", "unavailable") and name == "live_forecast":
            omitted = [r["symbol"] for r in data.get("excluded", []) if isinstance(r, dict)
                       and re.fullmatch(r"[0-9]{5,6}\.[A-Z]{2}", str(r.get("symbol", "")))]
            if omitted:
                detail["excluded"] = omitted[:6]
                if not prior:
                    warnings.append("未纳入本次预测：" + "、".join(omitted[:6]) + "。")
        if not valid:
            if not prior and name in FIGURE_TOOLS and any(t["name"] == name and t["ok"] for t in tools):
                warnings.append("重新计算未取得可核验结果，未沿用此前的图表。")
            continue
        figures = authority(event, day)
        if name in FIGURE_TOOLS and not figures:
            detail["status"] = "no_chart"
        note = _summary(name, data, figures)
        if note:
            detail["summary"] = note
        if prior:
            continue
        for item in figures:
            artifacts.append({**item, "as_of": day, "tool_index": i})
        for ref in sources(event, day):
            if ref not in evidence:
                if len(evidence) >= 60:
                    continue
                evidence.append(ref)
            detail.setdefault("source_indices", []).append(evidence.index(ref))
        if isinstance(data, dict):
            rows = data.get("stocks") or data.get("predictions") or []
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict) and isinstance(row.get("symbol"), str) and row["symbol"] not in subjects:
                        subjects.append(row["symbol"])
    return {"as_of": day, "tools": tools, "tool_details": details, "engine": "pi",
            "artifacts": artifacts[:24], "evidence": evidence, "warnings": warnings,
            "research_context": {"as_of": day, "stocks": subjects[:12]} if subjects else None}


def package(text, events, day, session_id, *, truncated=False):
    receipt = _receipts(events, day)
    tools = receipt["tools"]
    by_name = {tools[item["tool_index"]]["name"]: i for i, item in enumerate(receipt["artifacts"])
               if item.get("type") == "line"}
    # A prose marker can select an available figure, never supply its contents.
    placed = CHART_MARKER.sub(lambda m: "\n[[图表:" + str(by_name[m[1]]+1) + "]]\n"
                              if m[1] in by_name else "\n", text)
    answer, blocks = compose_answer(placed, {("图表", i) for i in by_name.values()})
    if not answer and not truncated:
        raise HTTPException(502, "FinGraghAgent 未生成有效回答。")
    if (tools and all(t["name"] != "web_search" for t in tools)
            and all(d["status"] in ("failed", "unavailable") for d in receipt["tool_details"])):
        note = "当前研究日没有查到可核验结果，不能判断走势或生成图表。"
        if not truncated:
            raise HTTPException(422, note)
        # Incomplete prose is not evidence. Preserve the existing fail-closed
        # check on wholly failed tools without disposing of a usable session.
        receipt["warnings"].append(note)
        answer, blocks = "", []
    if truncated:
        receipt["warnings"].append("模型到达服务端输出上限，" +
                                   ("以上为已生成部分。" if answer else "未产生可显示的正文。") +
                                   "可在当前对话继续提问。")
    return {**receipt, "session_id": session_id, "answer": answer, "answer_blocks": blocks,
            **({"finish_reason": "length"} if truncated else {})}


def _interrupted(events, day, status, detail):
    # Never return partial model output or a handle to a closed session.
    content = {"detail": detail}
    if events:
        content["partial"] = _receipts(events, day)
    return JSONResponse(content, status_code=status, headers=SESSION_ENDED)


def pi_chat_router(data_dir: Path, *, worker_type=None):
    from pi_worker import PiError, PiRateLimit, PiWorker, validate_prompt
    worker_type = worker_type or PiWorker
    router = APIRouter(prefix="/api/research/pi-chat")
    gate = asyncio.Lock()
    sessions: dict[str, Session] = {}
    async def forget(key):
        if (session := sessions.pop(key, None)) is not None:
            await session.worker.close()

    async def trim():
        now = monotonic()
        for key, session in list(sessions.items()):
            if now - session.touched > SESSION_TTL or session.worker.closed:
                await forget(key)

    async def close_all():
        for key in list(sessions):
            await forget(key)

    @router.get("/status")
    async def status(request: Request):
        local_request(request)
        config = await asyncio.to_thread(worker_type.status)
        try:
            bound = ceiling()
            companies = GraphHistory.for_peer_research(data_dir).companies
            universe = [{"symbol": s, "name": companies[s]["name"]} for s in sorted(companies)]
            latest = research_prices.latest_day(data_dir, bound, companies)
        except (ValueError, OSError, TypeError, KeyError):
            return {"available": False, "reason": "本地研究日期或图谱档案不可用。", "engine": "pi"}
        if not gate.locked():
            async with gate:
                await trim()
        return {**config, "ceiling": bound, "default_as_of": latest, "universe": universe, "engine": "pi",
                "today_search": pi_today_search.capability(config.get("available"))}

    @router.post("")
    async def prompt(body: Prompt, request: Request):
        local_request(request)
        config = await asyncio.to_thread(worker_type.status)
        if not config.get("available"):
            raise HTTPException(503, config.get("reason", "研究对话尚未配置。"))
        models = {m["selector"]: m["label"] for m in config.get("models", [])}
        selector = body.model_selector or next(iter(models), None)
        if selector is not None and selector not in models:
            raise HTTPException(409, "所选模型不再可用，请刷新页面后重选。", headers=SESSION_ENDED)
        try:
            query = body.question.strip()
            validate_prompt(query)
            day = date.fromisoformat(body.as_of)
            if day.isoformat() != body.as_of or body.as_of > ceiling() or (day - date.min).days < EVIDENCE_DAYS:
                raise ValueError()
        except (ValueError, PiError) as error:
            raise HTTPException(422, "请输入自然语言问题，并使用有效的研究日。") from error
        if gate.locked():
            raise HTTPException(429, "FinGraghAgent 正在处理另一条消息，请等待完成后重试。")
        async with gate:
            await trim()
            key = body.session_id
            search = False
            if body.mode == "today":
                try:
                    search = pi_today_search.require_today(body.as_of)["web_search"]
                except HTTPException as error:
                    if key:
                        error.headers = SESSION_ENDED
                    raise
            if key:
                session = sessions.get(key)
                if (not session or session.as_of != body.as_of or session.mode != body.mode
                        or session.model_selector != selector):
                    raise HTTPException(409, "此对话已结束或模型、研究日已变更，请新建对话。",
                                        headers=SESSION_ENDED)
            else:
                # "Latest" means the last local observation when opening this thread.
                # Follow-ups remain pinned even if a newer observation is imported.
                if body.mode == "latest":
                    try:
                        companies = GraphHistory.for_peer_research(data_dir).companies
                        latest = await asyncio.to_thread(research_prices.latest_day, data_dir, ceiling(), companies)
                    except (ValueError, OSError, TypeError, KeyError):
                        raise HTTPException(503, "暂时无法读取最新行情归档。") from None
                    if body.as_of != latest:
                        raise HTTPException(409, "最新行情归档已变更，请刷新页面或选择研究日。")
                if len(sessions) >= MAX_SESSIONS:
                    await forget(min(sessions, key=lambda k: sessions[k].touched))
                key = secrets.token_urlsafe(24)
                options = {"model_selector": selector} if selector is not None else {}
                if search:
                    options["today_search"] = True
                worker = worker_type(body.as_of, data_dir=data_dir, **options)
                session = sessions[key] = Session(worker, body.as_of, monotonic(), mode=body.mode,
                                                  model_selector=selector)
            events = deque(maxlen=25)  # one extra slot to detect truncation

            async def turn():
                if session.turns == 0:
                    await session.worker.start()
                result, truncated = "", False
                # Preserve invocation order even if parallel calls finish out
                # of order. An unfinished retry must not revive an older chart.
                pending = {}
                async for event in session.worker.prompt(query):
                    if event.get("type") == "tool_start":
                        slot = {"name": event["name"], "type": "tool_end", "ok": False}
                        events.append(slot)
                        pending[event["id"]] = slot
                    elif event.get("type") == "tool_end":
                        slot = pending.pop(event.get("id"), None)
                        if slot is None:  # workers without start notifications
                            events.append(event)
                        else:
                            slot.update(event)
                    if event.get("type") == "done":
                        result = event["text"]
                        truncated = event.get("finish_reason") == "length"
                return result, truncated
            task = asyncio.create_task(turn())
            try:
                while not task.done():
                    if await request.is_disconnected():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                        await forget(key)
                        raise HTTPException(499, "已断开当前研究对话。")
                    await asyncio.wait({task}, timeout=0.25)
                text, truncated = task.result()
                session.turns += 1
                session.touched = monotonic()
                packet = package(text, events, body.as_of, key, truncated=truncated)
                packet["mode"] = session.mode
                if selector is not None:
                    packet.update(model_selector=selector, model_label=models[selector])
                return packet
            except HTTPException as error:
                await forget(key)
                if events and error.status_code in (422, 502):
                    return _interrupted(events, body.as_of, error.status_code, error.detail)
                error.headers = {**(error.headers or {}), **SESSION_ENDED}
                raise
            except PiError as error:
                await forget(key)
                return _interrupted(events, body.as_of, 429 if isinstance(error, PiRateLimit) else 502, str(error))
            except asyncio.CancelledError:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await forget(key)
                raise

    return router, close_all
