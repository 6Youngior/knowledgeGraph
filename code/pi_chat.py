"""Local browser transport to the actual FinGraghAgent Pi process."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import re
from math import isfinite
import secrets
from time import monotonic
from urllib.parse import urlsplit
import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from final_graph import EVIDENCE_DAYS, GraphHistory
from research_tools import CHINA
from research_chat import DatedRequest, compose_answer, local_request
from research_artifacts import chart, views
import research_prices

CHART_MARKER = re.compile(r"(?m)^[ \t]*\[\[图表:([a-z_]{1,48})\]\][ \t]*$")
SESSION_TTL = 900
MAX_SESSIONS = 3
SESSION_ENDED = {"X-Fin-Session": "ended"}


class Prompt(DatedRequest):
    question: str = Field(min_length=1, max_length=1500)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{32}$")


@dataclass
class Session:
    worker: object
    as_of: str
    touched: float
    turns: int = 0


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
    elif event["name"] in {"search_industry_evidence", "read_industry_evidence"}:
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
            and r["available_at"] <= day]


def package(text, events, day, session_id):
    artifacts, by_name, evidence, tools, subjects = [], {}, [], [], []
    for event in events:
        if event.get("type") != "tool_end":
            continue
        name = event["name"]
        valid = event["ok"] and not (isinstance(event.get("data"), dict) and
                                     event["data"].get("status") == "unavailable")
        tools.append({"name": name, "ok": valid})
        # When a tool is called again in the same turn (e.g. after a peer
        # change), a chart marker must not point back to the old parameters.
        by_name.pop(name, None)
        if not valid:
            continue
        for item in authority(event, day):
            if len(artifacts) == 24:
                break
            if item.get("type") == "line":
                by_name.setdefault(name, len(artifacts))
            artifacts.append({**item, "as_of": day})
        for ref in sources(event, day):
            if ref not in evidence:
                evidence.append(ref)
        if isinstance(event.get("data"), dict):
            rows = event["data"].get("stocks") or event["data"].get("predictions") or []
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict) and isinstance(row.get("symbol"), str) and row["symbol"] not in subjects:
                        subjects.append(row["symbol"])
    # A prose marker can select an available figure, never supply its contents.
    placed = CHART_MARKER.sub(lambda m: "\n[[图表:" + str(by_name[m[1]]+1) + "]]\n"
                              if m[1] in by_name else "\n", text)
    answer, blocks = compose_answer(placed, {("图表", i) for i in by_name.values()})
    if not answer:
        raise HTTPException(502, "FinGraghAgent 未生成有效回答。")
    if tools and not any(t["ok"] for t in tools):
        raise HTTPException(422, "当前研究日没有查到可核验结果，不能判断走势或生成图表。")
    return {"session_id": session_id, "as_of": day, "answer": answer, "answer_blocks": blocks,
            "tools": tools[-24:], "evidence": evidence[:60], "artifacts": artifacts[:24],
            "research_context": {"as_of": day, "stocks": subjects[:12]} if subjects else None,
            "engine": "pi"}


def pi_chat_router(data_dir: Path, *, worker_type=None):
    from pi_worker import PiError, PiRateLimit, PiWorker, validate_prompt
    import pi_today_search

    worker_type = worker_type or PiWorker
    router = APIRouter(prefix="/api/research/pi-chat")
    gate = asyncio.Lock()
    sessions: dict[str, Session] = {}
    pi_today_search.install(router, gate, worker_type, data_dir)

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
            if key:
                session = sessions.get(key)
                if not session or session.as_of != body.as_of:
                    raise HTTPException(409, "此对话已结束或研究日已变更，请新建对话。",
                                        headers=SESSION_ENDED)
                if session.turns >= 24:
                    await forget(key)
                    raise HTTPException(409, "当前对话已达本地会话上限，请新建对话。", headers=SESSION_ENDED)
            else:
                if len(sessions) >= MAX_SESSIONS:
                    await forget(min(sessions, key=lambda k: sessions[k].touched))
                key = secrets.token_urlsafe(24)
                session = sessions[key] = Session(worker_type(body.as_of, data_dir=data_dir), body.as_of, monotonic())
            async def turn():
                if session.turns == 0:
                    await session.worker.start()
                result, events = "", []
                async for event in session.worker.prompt(query):
                    if event.get("type") == "tool_end" and len(events) < 24:
                        events.append(event)
                    if event.get("type") == "done":
                        result = event["text"]
                return result, events
            task = asyncio.create_task(turn())
            try:
                while not task.done():
                    if await request.is_disconnected():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                        await forget(key)
                        raise HTTPException(499, "已断开当前研究对话。")
                    await asyncio.wait({task}, timeout=0.25)
                text, events = task.result()
                session.turns += 1
                session.touched = monotonic()
                return package(text, events, body.as_of, key)
            except HTTPException as error:
                await forget(key)
                error.headers = {**(error.headers or {}), **SESSION_ENDED}
                raise
            except PiError as error:
                await forget(key)
                raise HTTPException(429 if isinstance(error, PiRateLimit) else 502, str(error),
                                    headers=SESSION_ENDED) from error
            except asyncio.CancelledError:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await forget(key)
                raise

    return router, close_all
