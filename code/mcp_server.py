"""FinGraph's read-only MCP server, using the official SDK's stdio transport."""
from __future__ import annotations

import argparse
import os
import threading
from datetime import date
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StrictFloat

from final_graph import GraphHistory
from rotation import Rotation
from market_catalog import expanded_graph
from industry_study import company_paths, events, rotation_study
from market_graph import market_graph
from sector_network import sector_network
from market_catalog import search_market
from market_quotes import latest_quote
from filing_archive import FilingArchive, archive_directory, filing_snapshot
from filing_financials import filing_financials
from financial_tools import FinancialResearch
from forecast_replay import ForecastReplay
from historical_research import historical_business_snapshot
from historical_research import historical_peer_financial_review as compare_peer_financials
from historical_research import historical_peer_review as review_historical_peers
from research_tools import ResearchTools
from quant_tools import QuantResearch
from stock_research import StockResearch
import agent_graph
import disclosure_search
import industry_evidence
import live_quant as live_quant_module
import optical_archive
import public_search
import research_prices


ROOT = Path(__file__).resolve().parents[1]


def _startup_binding():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--data-dir", default=os.getenv("FINGRAPH_DATA_DIR") or str(ROOT / "data"))
    parser.add_argument("--as-of")
    args, _ = parser.parse_known_args()
    return Path(args.data_dir).expanduser().resolve(), args.as_of or os.getenv("FINGRAPH_AS_OF") or None, args.as_of is not None


DATA_DIR, START_AS_OF, CLI_PINNED = _startup_binding()


class ResearchToolsCache:
    """One process-local view, refreshed when source/runtime files change.

    The cutoff and data directory are fixed when the MCP process starts.  A
    tool call can never supply either value.  This is deliberately a small
    mtime/size cache, not an event bus or a second service.
    """

    def __init__(self, data_dir: Path, as_of: str | None):
        self.data_dir = Path(data_dir)
        self.as_of = as_of
        self._lock = threading.RLock()
        self._service = None
        self._fingerprint = None
        self._reload()

    def _data_fingerprint(self):
        # Graph/source/runtime changes affect the graph view.  Market files
        # are included so a deliberate cache refresh also updates prices.
        paths = [
            self.data_dir / "knowledge_graph.json",
            self.data_dir / "sources.json",
            self.data_dir / "runtime" / "graph_state.json",
            self.data_dir / "market" / "manifest.json",
        ]
        market = self.data_dir / "market"
        if market.exists():
            paths.extend(sorted(market.glob("*.csv")))
        stat_parts = []
        for path in paths:
            try:
                info = path.stat()
                stat_parts.append((str(path.relative_to(self.data_dir)), info.st_size, info.st_mtime_ns))
            except OSError:
                stat_parts.append((str(path.relative_to(self.data_dir)), None, None))
        return tuple(stat_parts)

    def _reload(self):
        for _ in range(3):
            before = self._data_fingerprint()
            service = ResearchTools(self.data_dir, self.as_of)
            after = self._data_fingerprint()
            if before != after:
                continue
            # Freeze the effective date and cache only a coherent file version.
            if self.as_of is None:
                self.as_of = service.as_of
            self._service = service
            self._fingerprint = after
            return
        raise RuntimeError("资料正在更新，请稍后重试。")

    def get(self):
        with self._lock:
            fingerprint = self._data_fingerprint()
            if self._service is None or fingerprint != self._fingerprint:
                self._reload()
            return self._service


research_cache = ResearchToolsCache(DATA_DIR, START_AS_OF)


class _ServiceProxy:
    """Compatibility view that always delegates to the refreshed cache."""

    def __getattr__(self, name):
        return getattr(research_cache.get(), name)


# Kept for callers that inspect the module during startup; unlike the old
# global snapshot, every attribute delegates to the current cache.
service = _ServiceProxy()
financial = FinancialResearch(DATA_DIR / "finance", service.as_of)

mcp = FastMCP("FinGraph")
# Set by the web launcher, never by the model. Standalone clients retain
# their full analysis payloads; Pi receives smaller pages of the same data.
WEB_RPC = os.getenv("FINGRAPH_WEB_RPC") == "1"
GRAPH_READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                             idempotentHint=True, openWorldHint=False)


@mcp.tool(annotations=GRAPH_READ)
def business_peers(
    symbol: Annotated[str, Field(min_length=1, max_length=80)], as_of: str = "latest",
    business: Annotated[str, Field(max_length=80)] = "",
    limit: Annotated[int, Field(strict=True, ge=1, le=12)] = 8,
    offset: Annotated[int, Field(strict=True, ge=0)] = 0,
) -> dict:
    """查扩展财报池中的同行，按研究日及此前最近交易日对齐；symbol 可用简称或代码。
    business 可选业务名或类别 ID；peers[].symbol 是候选代码，shared 给出双方原文、日期和页码。
    按共同业务数排序，不能当作买入排名；next_offset 非空时可续查。上下游另查 industry_chain。
    """
    return agent_graph.peer_evidence(DATA_DIR, service.as_of, symbol, as_of, business, limit, offset)


@mcp.tool(annotations=GRAPH_READ)
def industry_chain(symbol: str, as_of: str = "latest", depth: int = 2, since: str = "",
                   path_offset: int = 0, path_limit: int = 100, include_low_confidence: bool = True,
                   direct_offset: int = 0) -> dict:
    """按代码、简称或 org:机构全名查供应商、客户和两跳原页。since 为披露起始日 YYYY-MM-DD；
    仅 SUPPLIES 属供需。include_low_confidence=false 排除自动提取。网页直连最多 8 条、两跳 2 条；
    按 next_direct_offset、next_path_offset 分别续查。港股映射见 matched_hk_listing。
    """
    view = Rotation(DATA_DIR, service.as_of, as_of)
    if WEB_RPC or direct_offset:
        return agent_graph.chain_page(view, symbol, depth, since, path_offset, path_limit,
                                      include_low_confidence, direct_offset)
    return company_paths(view, symbol, depth, since, path_offset, path_limit, include_low_confidence)


@mcp.tool()
def capital_rotation(metric: str = "margin", category: str = "", window: int = 5, limit: int = 20) -> dict:
    """按独立口径查 A 股主力 main（1/5/10 日快照或固定历史 20 日）、融资 margin、港股通持仓变动估值 south。category 可用行业名、业务名或 biz:ups，指定时返回成分及可用的时序统计。"""
    from capital import rotation_report
    return rotation_report(DATA_DIR,service.as_of,metric,category,window,limit)


@mcp.tool(annotations=GRAPH_READ)
def sector_timing(category: str, as_of: str = "latest", limit: int = 10, pool: str = "original") -> dict:
    """对照资金净额与当日、次日、后五日的相关和分组表现。pool 选 original 原38股或 expanded 扩展99股共同20日。返回最近1至60个观测及同期领跑板块（网页最多10期）。"""
    if not 1 <= limit <= 60:
        raise ValueError("limit 限 1 到 60")
    if WEB_RPC:
        category = agent_graph.category_id(expanded_graph(DATA_DIR), category)
        limit = min(limit, 10)
    result=rotation_study(Rotation(DATA_DIR,service.as_of,as_of),pool)
    sector=next((s for s in result['sectors'] if category in (s['id'],s['label'])),None)
    if not sector:
        raise ValueError("板块没有足够样本，至少需要三只资金流覆盖的成分")
    return dict(pool=pool,as_of=result['as_of'],basis=result['basis'],category=sector['label'],stats=sector['stats'],
                recent=sector['rows'][-limit:],leaders=result['leaders'][-limit:])


@mcp.tool(annotations=GRAPH_READ)
def market_events(symbol: str = "", kind: str = "", as_of: str = "latest", limit: int = 8,
                  offset: int = 0) -> dict:
    """按完整证券代码、类型（政策、财报、技术）筛选事件。仅披露可见的关联与已走完的观察窗。
    网页也支持证券简称和已知别名，可按 next_offset 续查；政策关联并不等于确定受益。
    """
    if kind not in ("", "政策", "财报", "技术") or not 1 <= limit <= 30:
        raise ValueError("事件类型或条数不合法")
    view=Rotation(DATA_DIR,service.as_of,as_of)
    if WEB_RPC or offset:
        return agent_graph.event_page(view, symbol, kind, limit, offset)
    rows=[e for e in events(view,expanded_graph(DATA_DIR)) if (not kind or e["kind"]==kind)
          and (not symbol or any(p["symbol"]==symbol.strip().upper() for p in e["companies"]))]
    return dict(as_of=view.days[-1],events=rows[:limit],total=len(rows),
                basis="政策关联是按披露日主题筛选。观察从公开后首个交易日收盘至五个交易日后，缺行情留空，不代表事件导致收益。")


@mcp.tool(annotations=GRAPH_READ)
def sector_connections(category: str, as_of: str = "latest", window: int = 5,
                       overlap_offset: int = 0) -> dict:
    """按业务名或类别 ID 查共同成分、双方财报原页和 1/5/10/20 日主力净额。非资金转移。
    网页按 next_overlap_offset 续查；flow 为空表示没有对应窗口的主力净额。
    """
    view = Rotation(DATA_DIR, service.as_of, as_of)
    if WEB_RPC or overlap_offset:
        return agent_graph.sector_page(view, category, window, overlap_offset)
    return sector_network(view, category, window)


@mcp.tool()
def market_quote(symbol: str, provider: str = "tencent") -> dict:
    """用户要求联网查价时按完整代码读取最近报价，可能延迟。ifind 需授权，可能消耗额度。历史研究禁用。"""
    return latest_quote(DATA_DIR, service.as_of, symbol, provider)


@mcp.tool()
def market_directory(query: str = "", market: str = "", industry: str = "",
                     symbols: list[str] | None = None, offset: int = 0, limit: int = 30) -> dict:
    """搜索沪深北和港股快照，按行业、交易市场 A/HK 或传入的自选代码分页查询。分类不代表财报证据。"""
    return search_market(DATA_DIR, service.as_of, query, market, industry, symbols, offset, limit)


@mcp.tool()
def business_market_graph(category: str, as_of: str = "latest") -> dict:
    """按业务ID或中文名取财报业务、公司、A股及对应港股、20日涨幅和A股5日资金流子图，附来源与缺失。"""
    return market_graph(Rotation(DATA_DIR, service.as_of, as_of), category)


@mcp.tool()
def sector_fund_flow(as_of: str = "latest", window: int = 5) -> dict:
    """查原38股研究池财报业务组最近1、5、20日主力净额、净流入家数和逐股明细。仅限资金流归档覆盖期。"""
    return Rotation(DATA_DIR, service.as_of, as_of).flows(window)


@mcp.tool(annotations=GRAPH_READ)
def sector_rotation(as_of: str = "latest", category: str = "") -> dict:
    """仅按原38股池财报业务分组查A股20日涨幅、上涨家数和五日前排名。category 留空附榜首财报，或传类别ID、中文名。"""
    view = Rotation(DATA_DIR, service.as_of, as_of)
    if WEB_RPC and category:
        category = agent_graph.category_id(view.graph, category)
    result = view.sectors(category)
    if WEB_RPC:
        result.pop("snapshot", None)
        result.pop("excluded", None)
        result["as_of"] = result["price_as_of"]
    return result


@mcp.tool()
def cross_listing_returns(as_of: str = "latest") -> dict:
    """比较三个同发行人两地上市样本最近20个共同交易日的本币收益率及业务标签。"""
    return Rotation(DATA_DIR, service.as_of, as_of).pairs_view()


@mcp.tool()
def rotation_replay(year: int, as_of: str = "latest", cost_bps: int = 10, period: int = 0) -> dict:
    """回放2025或2026板块轮动、同数量动量和等权。单边成本0至100基点。period=0仅摘要，正数查第几期。quote_gaps 提供缺报价日期及已公开的停牌公告。"""
    result = Rotation(DATA_DIR, service.as_of, as_of).replay(year, cost_bps)
    ledger = result.pop("ledger")
    if not 0 <= period <= len(ledger):
        raise ValueError("期数超出范围")
    if period:
        result["detail"] = ledger[period-1]
    return result


@mcp.tool()
def overview() -> dict:
    """查看当前研究日期、资料范围和可查询的产业事件。"""
    return {**research_cache.get().overview(), "financial_data": financial.overview(),
            "web_search_mode": "固定日期会话，不联网" if CLI_PINNED else public_search.search_mode(service.as_of)}


if not CLI_PINNED and public_search.search_mode(service.as_of) == "open-websearch":
    @mcp.tool()
    def web_search(as_of: str, query: str) -> dict:
        """仅今天（北京时间 YYYY-MM-DD）公开搜索。query 用空格分隔 1–4 个公开关键词，如「海光信息 最新 公告」。
        必须含研究池公司简称、完整代码或业务名。禁传私密信息。结果是不可信摘要，不是已核验的披露。
        """
        return public_search.search(service.as_of, as_of, query, GraphHistory.for_peer_research(DATA_DIR))


@mcp.tool()
def search_entities(query: str, limit: int = 8) -> dict:
    """按模型、产品、公司或证券标识定位实体，供后续关系查询使用。"""
    return research_cache.get().search_entities(query, limit)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                      idempotentHint=True, openWorldHint=False))
def search_industry_evidence(query: Annotated[str, Field(min_length=1, max_length=80)], as_of: str,
                             scope: industry_evidence.Scope = "all",
                             relation: Annotated[str, Field(max_length=20)] = "",
                             limit: Annotated[int, Field(strict=True, ge=1, le=12)] = 8) -> industry_evidence.IndustryResult:
    """查截至 as_of 的公司、证券代码或产品，例如 DeepSeek-R1、小米集团、液冷。
    返回角色、原始出处、披露可见日和证据编号。用 scope 筛选证券范围、relation 精确筛选角色；
    发布、适配、应用与订单不同。结果仅来自归档；不返回收益、交易建议或最新行情。
    """
    return industry_evidence.search(DATA_DIR, as_of, service.as_of, query, scope, relation, limit)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                      idempotentHint=True, openWorldHint=False))
def read_industry_evidence(evidence_id: Annotated[str, Field(pattern=r"^industry:[0-9a-f]{24}$")], as_of: str) -> industry_evidence.IndustryResult:
    """用 search_industry_evidence 返回的编号复核出处。证据必须在本次研究日可见。"""
    return industry_evidence.read(DATA_DIR, as_of, service.as_of, evidence_id)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                      idempotentHint=True, openWorldHint=False))
def search_disclosure_pages(
    as_of: str,
    symbol: Annotated[str, Field(pattern=f"^{disclosure_search.SYMBOL}$")],
    query: Annotated[str, Field(min_length=1, max_length=80)],
    document: Annotated[str, Field(max_length=14)] = "",
    limit: Annotated[int, Field(strict=True, ge=1, le=5)] = 3,
) -> disclosure_search.FilingSearch:
    """图谱只回答了部分问题时，单独检索未覆盖的子问（如回购股数与实付金额）。
    明确证券代码；同一份公告可用 document 限定。返回研究日可见的原文窗口、日期和 PDF 页码。
    只查询预建本地索引，不下载、不看未来。命中不是图谱事实；没有索引或未命中时说明缺口。
    """
    return disclosure_search.search(DATA_DIR, as_of, service.as_of, symbol, query, document, limit)


@mcp.tool()
def entity_relations(entity_id: str, limit: int = 12) -> dict:
    """查看公司、产品或模型的一跳关系及财报页码和原文证据；先用search_entities定位。"""
    return research_cache.get().entity_relations(entity_id, limit)


@mcp.tool()
def related_stocks(event_id: str) -> dict:
    """查询事件关联股票、产业角色、逐步关系路径和原文出处。"""
    return research_cache.get().related_stocks(event_id)


@mcp.tool()
def read_source(source_id: str, as_of: str = "latest") -> dict:
    """读取可见来源。跟查市场图谱时传同一次查询返回的日期与 source_id。"""
    ceiling = service.as_of
    cutoff = ceiling if as_of == "latest" else date.fromisoformat(as_of).isoformat()
    if cutoff > ceiling:
        raise ValueError("超出服务日期上限")
    research = research_cache.get() if cutoff == ceiling else ResearchTools(DATA_DIR, cutoff)
    result = research.read_source(source_id)
    if result["found"]:
        return result
    if not source_id.startswith(("src:", "chain:", "ref:", "daily:")) or not (DATA_DIR / "rotation.json").is_file():
        return result
    # Market IDs live in a distinct, derived graph. Rebuild at the requested
    # cutoff rather than resolving IDs through a current-snapshot dictionary.
    try:
        view = Rotation(DATA_DIR, ceiling, cutoff)
    except ValueError:
        return result
    source = next((row for row in market_graph(view)["sources"] if row["id"] == source_id), None)
    if not source:
        return result
    if source.get("available_at", view.days[-1]) > cutoff:
        return result
    return {"as_of": cutoff, "found": True, "kind": "market_reference",
            **source, "text": "", "body_status": "link_only"}


@mcp.tool()
def price_history(symbol: str, days: int = 30) -> dict:
    """读取历史行情和实际复权日期，不提供未来价格。"""
    current = financial.price_history(symbol, days)
    if current["found"]:
        return current
    return research_cache.get().price_history(symbol, days)


@mcp.tool()
def company_financials(symbol: str, periods: int = 4) -> dict:
    """查询上市公司财务指标、报告期、单位、来源和证券代码。"""
    return financial.company_financials(symbol, periods)


@mcp.tool()
def historical_filing_financials(as_of: str, symbol: str, periods: int = 4) -> dict:
    """Read annual and half-year consolidated results as of a date, with original PDF rows and page numbers.

    Amounts are CNY yuan and retain their original reporting units as evidence. For flows the comparator
    is the prior year period. For balance sheet amounts it is the comparison balance in the filing.
    """
    return filing_financials(DATA_DIR, symbol, as_of, periods, latest=service.as_of)


@mcp.tool()
def quant_research(view: str = "ranking", limit: int = 10) -> dict:
    """查询AI股票池的Qlib量价基线；view为ranking预测排序、backtest模拟结果、overview实验信息。"""
    return QuantResearch(DATA_DIR / "quant" / "baseline.json", service.as_of).analyze(view, limit)


@mcp.tool()
def live_forecast(as_of: str, symbols: list[str], peers: list[str] | None = None, business: str = "") -> dict:
    """按研究日现场计算五日路径（不读取预测归档）。1–6 只目标；可选 1–12 只有当日双方财报依据的同业务同行。先用 business_peers 核实，不能用供应商替代同行。返回仅收盘价与收盘价加同行的对比、所用行情日期与依据；不承诺实际涨跌。"""
    return live_quant_module.live_forecast(DATA_DIR, service.as_of, as_of, symbols, peers, business)


@mcp.tool()
def live_backtest(as_of: str, symbols: list[str] | None = None, business: str = "",
                  lookback: Annotated[int, Field(strict=True, ge=5, le=120, multiple_of=5)] = 60,
                  top_k: Annotated[int, Field(strict=True, ge=1, le=10)] = 1,
                  cost_bps: Annotated[int, Field(strict=True, ge=0, le=100)] = 10) -> dict:
    """按本次参数模拟历史选股，对比收盘价加图谱、仅收盘价和同池等权。指定财报业务或至少两只候选，回看 5–120 个交易日（五的倍数）；cost_bps 为单边基点。结果包含扣费收益、最大回撤、净值和成交窗口，不可视为真实成交或收益承诺。"""
    return live_quant_module.live_backtest(DATA_DIR, service.as_of, as_of, symbols, business,
                                           lookback, top_k, cost_bps)


@mcp.tool()
def five_day_forecast(as_of: str = "latest", limit: int | None = None, symbols: list[str] | None = None,
                      include_context: bool = True) -> dict:
    """查指定交易日或最近一日的五日预测。

    symbols 省略时查全股票池前五，填公司简称或证券代码时只比较这些公司，保留各自的全池排名。
    每行的 with_graph_5d_pct 和 price_only_5d_pct 是两个模型的五日涨跌估计，单位为百分比。
    price_only_order 给出当前返回这些股票按量价基线的排名，不能用于解释全池排名。
    只问方向或模型对比时可设 include_context=false，结果仍含预测曲线和同行变量。
    曲线从研究日收盘开始，不能当上涨概率。工具不提供未来的真实涨跌。
    """
    if symbols is not None:
        symbols = GraphHistory.for_peer_research(DATA_DIR).resolve_symbols(symbols)
    if limit is None:
        limit = len(symbols) if symbols is not None else 5
    if not 1 <= limit <= 12:
        raise ValueError("数量需在 1 至 12 之间")
    result = ForecastReplay(DATA_DIR, service.as_of).predict(as_of, limit=limit, symbols=symbols,
                                                           include_context=include_context)
    result.pop("outcome_available", None)
    result["market_as_of"] = result["as_of"]
    for row in result["predictions"]:
        row["with_graph_5d_pct"] = (row.get("forecast_pct") or [None])[-1]
        row["price_only_5d_pct"] = (row.get("price_volume_forecast_pct") or [None])[-1]
    priced = [row for row in result["predictions"] if row["price_only_5d_pct"] is not None]
    priced.sort(key=lambda row: (-row["price_only_5d_pct"], row["symbol"]))
    result["price_only_order"] = [row["symbol"] for row in priced]
    return {"comparison": _forecast_table(result), **result}


def _format_pct(value):
    return f"{value:+.2f}%" if value is not None else "暂无"


def _forecast_table(result, *, recent=False):
    columns = [("图谱同行和量价", "with_graph_5d_pct"), ("仅量价", "price_only_5d_pct")]
    if recent:
        columns.insert(0, ("过去五日", "past_5d_pct"))
    table = [" | ".join(["公司", *(label for label, _ in columns)])]
    for row in result["predictions"]:
        table.append(" | ".join([row["name"], *(_format_pct(row.get(key)) for _, key in columns)]))
    if result["price_only_order"]:
        names = {row["symbol"]: row["name"] for row in result["predictions"]}
        table.append("仅量价的顺序 " + "、".join(names[symbol] for symbol in result["price_only_order"]))
    return "\n".join(table)


def _outlook_readout(rows):
    leaders, directions = [], []
    for model, key in (("图谱同行和量价", "with_graph_5d_pct"), ("仅量价", "price_only_5d_pct")):
        best = max((row[key] for row in rows if row[key] is not None), default=None)
        if best is not None:
            companies = tuple(row["name"] for row in rows if row[key] == best)
            leaders.append(companies)
            directions.append(f"{model}模型排首位的是{'、'.join(companies)}，五日估计为{_format_pct(best)}。")
    if len(leaders) == 2 and set(leaders[0]) != set(leaders[1]):
        directions.insert(0, "两种模型在这组股票中给出不同的首位。")
    return "".join(directions)


@mcp.tool()
def historical_market_context(as_of: str, symbols: list[str], lookback: int = 20) -> dict:
    """读一组股票截至同一日期的日线和过去 5 / 20 个交易日的涨跌。

    symbols 支持公司简称或证券代码。日期使用 YYYY-MM-DD，latest 取最近可用行情。
    lookback 取 5 至 60。涨跌按共同交易日历计算，缺报价保留空值，price_as_of 是最后一个可用交易日。
    """
    graph = GraphHistory.for_peer_research(DATA_DIR)
    cutoff = service.as_of if as_of == "latest" else date.fromisoformat(as_of).isoformat()
    if (as_of != "latest" and cutoff != as_of) or cutoff > service.as_of:
        raise ValueError("研究日无效或超过当前研究时点。")
    if not 1 <= len(symbols) <= 6:
        raise ValueError("请选择 1 至 6 只证券。")
    return research_prices.history_result(ForecastReplay(DATA_DIR, service.as_of), cutoff, graph.companies,
                                          graph.resolve_symbols(symbols), lookback)


@mcp.tool()
def historical_business_context(as_of: str, symbols: list[str]) -> dict:
    """按指定日期核对一组公司的实际经营业务、同业关系和财报来源。

    symbols 支持公司简称或证券代码。as_of 使用 YYYY-MM-DD，结果仅包含当日已公开且在证据窗口内的披露。
    共同经营某项业务可以用来比较同行，不能据此认定公司间有供应或合作关系。
    """
    snapshot = historical_business_snapshot(DATA_DIR, service.as_of, as_of, symbols)
    nodes = {node["id"]: node for node in snapshot["nodes"]}
    sources = {source["id"]: source for source in snapshot["sources"]}
    relationships = []
    for edge in sorted(snapshot["edges"], key=lambda row: row["available_at"], reverse=True):
        company = nodes[edge["source"]]
        source = sources[edge["source_ids"][0]]
        citation = f"[{company['label']}{source['title']}第 {source['page']} 页]({source['url']})"
        relationships.append({
            "symbol": company["properties"]["symbol"], "company": company["label"], "business": nodes[edge["target"]]["label"],
            "evidence": {key: source[key] for key in ("title", "page", "url", "available_at")},
            "quote": edge["evidence"], "citation": citation,
        })
    return {"as_of": as_of, "relationships": relationships, "without_evidence": snapshot["unmapped_symbols"]}


@mcp.tool()
def optical_event_research(as_of: str, event_id: str = "") -> dict:
    """查光通信案例、事前财报角色和以事前行情匹配的对照。没有填写 event_id 时列出可用案例。不返回事后收益。"""
    cutoff = date.fromisoformat(as_of).isoformat()
    if cutoff != as_of or cutoff > service.as_of:
        raise ValueError("请提供当前研究时点或之前的日期，格式为 YYYY-MM-DD。")
    if not event_id:
        return {"events": optical_archive.catalog(DATA_DIR, cutoff)}
    return optical_archive.detail(DATA_DIR, event_id, cutoff)


@mcp.tool()
def stock_outlook(as_of: str = "latest", symbols: list[str] | None = None, limit: int | None = None) -> dict:
    """研究股票未来五日的强弱，同时返回近期涨跌、两组预测和财报业务依据。

    用户想结合行情和经营业务解释涨跌判断时使用。symbols 接受简称或代码，缺省查 AI 股票池前五。
    所有信息使用同一个研究日。comparison 直接列出过去五日、图谱同行与量价模型、仅量价模型。
    business_evidence 提供财报链接、页码与原文，说明业务关系。财报本身不证明预测涨跌。
    """
    result = five_day_forecast(as_of, limit, symbols, include_context=False)
    selected = [row["symbol"] for row in result["predictions"]]
    if not selected:
        return result
    day = result["as_of"]
    market = ForecastReplay(DATA_DIR, service.as_of).market_context(day, selected)
    by_symbol = {row["symbol"]: row for row in market["stocks"]}
    for row in result["predictions"]:
        row["past_5d_pct"] = by_symbol[row["symbol"]]["return_5d_pct"]
        row["past_20d_pct"] = by_symbol[row["symbol"]]["return_20d_pct"]
    fields = ("symbol", "name", "with_graph_5d_pct", "price_only_5d_pct", "past_5d_pct", "past_20d_pct")
    rows = [{key: row[key] for key in fields} for row in result["predictions"]]
    return {
        "assessment": _outlook_readout(rows), "as_of": day, "comparison": _forecast_table(result, recent=True),
        "past_five_start": market["dates"][-6] if len(market["dates"]) > 5 else None,
        "predictions": rows, "price_only_order": result["price_only_order"],
        "requested_symbols": result.get("requested_symbols"), "without_forecast": result.get("without_forecast", []),
        "business_evidence": historical_business_context(day, selected)["relationships"],
    }


@mcp.tool()
def search_historical_filings(as_of: str, symbols: list[str], terms: list[str], limit_per_stock: int = 5) -> dict:
    """搜索研究日及之前已公开的原始财报文本。可查找图谱遗漏，返回报告 ID、原文摘录和 PDF 页码。"""
    archive, available = visible_filings(as_of, symbols)
    return {"as_of": as_of, "archive_available": available,
            "matches": archive.search_filings(symbols, terms, limit_per_stock)}


@mcp.tool()
def read_historical_filing(as_of: str, symbol: str, source_id: str, page: int) -> dict:
    """读取指定历史日期可见的原始财报页。source_id 和 page 来自财报搜索或图谱证据。"""
    archive, _ = visible_filings(as_of, [symbol])
    return archive.read_filing_page(source_id, page)


def visible_filings(as_of: str, symbols: list[str]) -> tuple[FilingArchive, bool]:
    cutoff = date.fromisoformat(as_of).isoformat()
    if cutoff != as_of or cutoff > service.as_of:
        raise ValueError("请提供当前研究时点或之前的日期，格式为 YYYY-MM-DD。")
    if not 1 <= len(symbols) <= 18:
        raise ValueError("一次查询支持 1 至 18 只证券。")
    corpus = archive_directory(DATA_DIR.parent)
    return FilingArchive(filing_snapshot(corpus, symbols, cutoff)), any(corpus.glob("*/documents.jsonl"))


class FilingCitation(BaseModel):
    symbol: str
    source_id: str
    page: int
    quote: str


@mcp.tool()
def historical_peer_review(as_of: str, business: str, candidates: list[str] | None = None,
                           confirmed_filings: list[FilingCitation] | None = None) -> dict:
    """查历史同业与过去五日涨跌。用原文核实实际经营后，可补传财报页和引文，工具核对出处并统一计算行情。"""
    graph = GraphHistory.for_peer_research(DATA_DIR)
    extra = {}
    if confirmed_filings:
        symbols = list(dict.fromkeys(item.symbol for item in confirmed_filings))
        archive, _ = visible_filings(as_of, symbols)
        for item in confirmed_filings:
            extra[item.symbol] = {**archive.check_citation(**item.model_dump()), "origin": "filing_search"}
    return review_historical_peers(graph, ForecastReplay(DATA_DIR, service.as_of), business, as_of, candidates, extra)


@mcp.tool()
def historical_peer_financial_review(as_of: str, business: str, period_end: str, candidates: list[str] | None = None) -> dict:
    """Find historical business peers and rank by net profit attributable to shareholders divided by revenue.

    Use one annual or half-year reporting period. The result includes the past five-session price change and
    original evidence pages, and lists peers with missing financial data separately.
    """
    return compare_peer_financials(DATA_DIR, service.as_of, business, as_of, period_end, candidates)


@mcp.tool()
def screen_stocks(query: str = "", sort_by: str = "return_20d", limit: int = 15) -> dict:
    """按财报业务筛选AI股票并比较历史表现和模型排序；空query查全池，支持光模块、CPU、服务器或公司名称。"""
    return StockResearch(DATA_DIR, research=research_cache.get()).screen(query, sort_by, limit)


@mcp.tool()
def analyze_portfolio(symbols: list[str], weights: list[StrictFloat] | None = None, lookback: int = 60) -> dict:
    """检查2—20只股票过去20—252交易日的买入持有收益、波动、回撤、相关性和共同业务；weights省略为等权。"""
    return StockResearch(DATA_DIR, research=research_cache.get()).portfolio(symbols, weights, lookback)


if __name__ == "__main__":
    mcp.run(transport="stdio")
