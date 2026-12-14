"""FinGraph local research dashboard API and production frontend host."""
from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote as urlquote, urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictFloat

from graph_store import GraphStore
from extraction import ExtractionService
from market import MarketData
from market_catalog import capital_details, explorer
from research import ResearchService
from research_chat import chat_router, local_request
from pi_chat import pi_chat_router
from report_pdf import research_pdf
import optical_archive
import profit_case
import ai_atlas
from market_quotes import latest_quote
from filing_financials import filing_financials
from financial_tools import FinancialResearch
from final_graph import GraphHistory
from forecast_replay import ForecastReplay
from course_backtest import course_backtest
from historical_research import historical_business_snapshot, historical_peer_financial_review, historical_peer_review
from research_tools import CHINA
from quant_tools import QuantResearch
from stock_research import StockResearch

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


class ExtractRequest(BaseModel):
    sample_id: str | None = None
    text: str | None = Field(default=None, max_length=16000)
    title: str | None = Field(default=None, max_length=300)
    url: str | None = Field(default=None, max_length=2000)
    mode: Literal["auto", "live", "replay"] = "auto"


class IngestRequest(BaseModel):
    extraction_id: str


class BriefRequest(BaseModel):
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class PortfolioRequest(BaseModel):
    symbols: list[str] = Field(min_length=2, max_length=20)
    weights: list[StrictFloat] | None = None
    lookback: int = Field(default=60, ge=20, le=252, strict=True)
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class ResearchReportRequest(BaseModel):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    html: str = Field(min_length=1, max_length=300_000)


def create_app(data_dir: Path | None = None, persist=True):
    application = FastAPI(title="FinGraghAgent", version="0.2.0",
                          description="人工智能产业股票的金融分析、知识图谱与量化研究。")
    store = GraphStore(data_dir or ROOT / "data", persist=persist)
    market = MarketData(store.data_dir)
    extraction = ExtractionService(store, ROOT)
    research = ResearchService(store, market)
    application.state.store = store
    application.state.extraction = extraction
    application.include_router(chat_router(store.data_dir, allow_model=False))
    pi_router, close_pi = pi_chat_router(store.data_dir)
    application.include_router(pi_router)
    application.router.add_event_handler("shutdown", close_pi)
    application.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                               allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    @application.exception_handler(KeyError)
    async def not_found(_, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"detail": str(exc.args[0])})

    @application.exception_handler(ValueError)
    async def invalid(_, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @application.get("/api/health")
    def health():
        capability = extraction.capability()
        return {"status": "ok", "engine": "NetworkX · typed property graph", "version": "0.2.0",
                "llm_available": capability["available"], "llm_provider": capability["provider"]}

    @application.get("/api/overview")
    def overview():
        return {**store.overview(), "llm": extraction.capability()}

    @application.get("/api/events")
    def events():
        return {"events": list(store.events.values())}

    @application.get("/api/finance")
    def finance_overview(as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return FinancialResearch(store.data_dir / "finance", as_of).overview()

    @application.get("/api/finance/filings/{symbol}")
    def historical_filing_financials(symbol: str, as_of: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
                                     periods: int = Query(default=4, ge=1, le=8)):
        return filing_financials(store.data_dir, symbol, as_of, periods, latest=datetime.now(CHINA).date().isoformat())

    @application.get("/api/quant")
    def quant_results(view: Literal["overview", "ranking", "backtest"] = "ranking",
                      limit: int = Query(default=10, ge=1, le=50),
                      as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return QuantResearch(store.data_dir / "quant" / "baseline.json", as_of).analyze(view, limit, include_curve=True)

    @application.get("/api/stocks/screen")
    def screen_stocks(query: str = Query(default="", max_length=100),
                      sort_by: Literal["name", "return_20d", "return_60d", "volatility_annualized", "model_score"] = "return_20d",
                      limit: int = Query(default=40, ge=1, le=50),
                      as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return StockResearch(store.data_dir, as_of).screen(query, sort_by, limit)

    @application.get("/api/stocks/peers/options")
    def historical_peer_options():
        graph = GraphHistory.for_peer_research(store.data_dir)
        dates = ForecastReplay(store.data_dir).comparison_dates()
        return {"dates": dates, "categories": list(graph.categories.values()), "companies": list(graph.companies.values())}

    @application.get("/api/stocks/business-context")
    def stock_business_context(as_of: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
                               symbols: str = Query(min_length=1, max_length=140)):
        today = datetime.now(CHINA).date().isoformat()
        return historical_business_snapshot(store.data_dir, today, as_of, symbols.split(","))

    @application.get("/api/stocks/peers")
    def historical_peers(as_of: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
                         business: str = Query(min_length=1, max_length=80),
                         symbols: str | None = Query(default=None, max_length=400)):
        graph = GraphHistory.for_peer_research(store.data_dir)
        return historical_peer_review(graph, ForecastReplay(store.data_dir), business, as_of,
                                      symbols.split(",") if symbols is not None else None)

    @application.get("/api/stocks/peers/financials")
    def historical_peer_financials(as_of: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
                                  period_end: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
                                  business: str = Query(min_length=1, max_length=80),
                                  symbols: str | None = Query(default=None, max_length=400)):
        return historical_peer_financial_review(store.data_dir, datetime.now(CHINA).date().isoformat(), business,
                                                as_of, period_end, symbols.split(",") if symbols is not None else None)

    @application.get("/api/forecast/dates")
    def forecast_dates():
        return ForecastReplay(store.data_dir, ceiling=os.getenv("FINGRAPH_AS_OF") or None).dates()

    @application.get("/api/forecast/evaluation")
    def forecast_evaluation():
        return ForecastReplay(store.data_dir).evaluation()

    @application.get("/api/forecast/course-backtest")
    def course_backtest_evidence():
        try:
            return course_backtest(store.data_dir)
        except (OSError, KeyError, TypeError, ValueError):
            raise HTTPException(status_code=503, detail="课程回测归档不可用。") from None

    @application.get("/api/forecast/{as_of}")
    def forecast_research(as_of: str, graph_symbol: str | None = Query(default=None, max_length=12)):
        return ForecastReplay(store.data_dir).predict(as_of, graph_symbol=graph_symbol)

    @application.get("/api/forecast/{as_of}/outcome")
    def forecast_outcome(as_of: str):
        return ForecastReplay(store.data_dir).reveal(as_of)

    @application.post("/api/portfolio/analyze")
    def analyze_portfolio(body: PortfolioRequest):
        return StockResearch(store.data_dir, body.as_of).portfolio(body.symbols, body.weights, body.lookback)

    @application.get("/api/stocks/graph")
    def business_graph(query: str = Query(default="", max_length=100),
                       symbols: str | None = Query(default=None, max_length=220),
                       as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return StockResearch(store.data_dir, as_of).business_graph(query, symbols.split(",") if symbols else None)

    @application.get("/api/finance/{symbol}")
    def financial_reports(symbol: str, periods: int = Query(default=4, ge=1, le=8),
                          as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return FinancialResearch(store.data_dir / "finance", as_of).company_financials(symbol, periods)

    def market_ceiling():
        now = datetime.now(CHINA).date()
        return min(now, date.fromisoformat(os.getenv("FINGRAPH_AS_OF") or now.isoformat())).isoformat()

    def optical_ceiling(request: Request):
        local_request(request)
        return market_ceiling()

    @application.get("/api/ai-atlas")
    def product_atlas(request: Request, as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        ceiling = optical_ceiling(request)
        if as_of and as_of > ceiling:
            raise ValueError("图谱日期超过当前研究范围")
        return ai_atlas.atlas(store.data_dir, as_of or ceiling)

    @application.get("/api/profit-case")
    def historical_example(request: Request, reveal: bool = False):
        ceiling = optical_ceiling(request)
        try:
            return profit_case.dossier(store.data_dir, ceiling, reveal=reveal)
        except OSError:
            raise HTTPException(status_code=503, detail="案例归档不可用。") from None

    @application.get("/api/optical-events")
    def optical_catalog(request: Request):
        return {"events": optical_archive.catalog(store.data_dir, optical_ceiling(request))}

    @application.get("/api/optical-events/{event_id}")
    def optical_event(event_id: str, request: Request):
        return optical_archive.detail(store.data_dir, event_id, optical_ceiling(request))

    @application.get("/api/optical-events/{event_id}/outcome")
    def optical_outcome(event_id: str, request: Request):
        return optical_archive.outcome(store.data_dir, event_id, optical_ceiling(request))

    @application.get("/api/research")
    def research_overview():
        return research.overview()

    @application.get("/api/research/{event_id}")
    def research_detail(event_id: str, as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return research.detail(event_id, as_of)

    @application.post("/api/research/{event_id}/brief")
    def research_brief(event_id: str, body: BriefRequest):
        return research.brief(event_id, body.as_of)

    @application.get("/api/graph")
    def graph(event_id: str | None = None, q: str | None = Query(default=None, max_length=200),
              relation_group: str | None = None, as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return store.query_graph(event_id, q, relation_group, as_of)

    @application.get("/api/events/{event_id}")
    def event_detail(event_id: str, as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return store.event_detail(event_id, as_of)

    @application.get("/api/stocks/related")
    def related(event_id: str | None = None, as_of: str | None = None):
        return {"stocks": store.related_stocks(event_id, as_of)}

    @application.get("/api/market/{symbol}")
    def market_window(symbol: str, event_id: str | None = None, window: int = Query(default=5, ge=1, le=20),
                      as_of: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
        return market.event_window(symbol, store.event(event_id), window, as_of)

    @application.get("/api/sources")
    def sources():
        return {"sources": list(store.sources.values())}

    @application.get("/api/sources/{source_id}")
    def source(source_id: str):
        if source_id not in store.sources:
            raise KeyError("来源不存在")
        return store.sources[source_id]

    @application.get("/api/extraction/samples")
    def samples():
        return {"samples": extraction.public_samples()}

    @application.post("/api/extract")
    def extract(body: ExtractRequest):
        if body.url and urlparse(body.url).scheme not in {"http", "https"}:
            raise ValueError("来源链接必须是 http 或 https URL")
        try:
            return extraction.extract(**body.model_dump())
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @application.post("/api/ingest")
    def ingest(body: IngestRequest):
        return extraction.ingest(body.extraction_id)

    @application.post("/api/reset")
    def reset():
        return store.reset()

    # Static mounts follow API routes, so unknown /api URLs are never swallowed by SPA HTML.
    dist = ROOT / "visualization" / "dist"
    site = ROOT / "site"
    course = ROOT / "docs" / "final"
    application.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False), name="assets")
    application.mount("/static", StaticFiles(directory=site, check_dir=False), name="static")
    application.mount("/course", StaticFiles(directory=course, check_dir=False), name="course")

    def workbench_page():
        if not (dist / "index.html").exists():
            return HTMLResponse(
                "<h1>FinGragh Agent</h1><p>研究工作台尚未构建，请在 visualization 中执行 npm ci 与 npm run build。</p>",
                status_code=503,
            )
        return FileResponse(dist / "index.html")

    @application.get("/api/market-explorer")
    def market_explorer(compact: bool = False):
        result = explorer(store.data_dir, market_ceiling(), compact=compact)
        result['updater'] = getattr(application.state,'daily',False)
        return result

    @application.get("/api/market-capital")
    def market_capital():
        return capital_details(store.data_dir, market_ceiling())

    @application.post("/api/market-quote")
    def quote(request: Request, symbol: str, provider: Literal["tencent","ifind"]="tencent"):
        local_request(request)
        return latest_quote(store.data_dir, market_ceiling(), symbol, provider)

    @application.get("/watchlist")
    def watchlist():
        return FileResponse(site / "watchlist.html")

    @application.get("/chat")
    def conversation():
        return FileResponse(site / "chat.html")

    @application.post("/api/research/report.pdf")
    def download_research_report(body: ResearchReportRequest, request: Request):
        local_request(request)
        try:
            pdf = research_pdf(body.html, body.day)
        except ImportError:
            raise HTTPException(503, "报告仍可预览。请更新项目依赖以启用 PDF 导出。") from None
        filename = urlquote(f"研究会话报告-{body.day}.pdf")
        return Response(pdf, media_type="application/pdf", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Cache-Control": "no-store",
        })

    @application.get("/app")
    def workbench():
        return workbench_page()

    @application.get("/")
    def index():
        landing = site / "index.html"
        if landing.exists():
            return FileResponse(landing)
        return workbench_page()

    @application.get("/showcase")
    def showcase():
        return FileResponse(site / "index.html") if (site / "index.html").exists() else workbench_page()

    return application


app = create_app()

if __name__ == "__main__":
    import uvicorn
    from refresh_capital import start_watcher
    app.state.daily = start_watcher()
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("FINGRAPH_PORT", "8000")))
