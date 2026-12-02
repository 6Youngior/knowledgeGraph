import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import type { EChartsOption } from 'echarts';
import { AlertCircle, ArrowUpRight, Check, RefreshCw, Search, SlidersHorizontal, X } from 'lucide-react';
import { EChart } from '../components/EChart';
import BusinessGraph from './BusinessGraph';

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api';

type SortBy = 'name' | 'return_20d' | 'return_60d' | 'volatility_annualized' | 'model_score';

interface ProductRef {
  id: string;
  label: string;
}

interface Evidence {
  source_id: string;
  title: string;
  url: string;
  published_at?: string | null;
  quote?: string | null;
}

interface StockMetrics {
  return_20d?: number | null;
  return_60d?: number | null;
  volatility_annualized?: number | null;
  max_drawdown?: number | null;
  observations?: number | null;
}

interface ScreenRow {
  symbol: string;
  name: string;
  segment?: string | null;
  company_id?: string | null;
  graph_covered: boolean;
  matched_products: ProductRef[];
  matched_industries?: ProductRef[];
  evidence: Evidence[];
  metrics: StockMetrics;
  model_score?: number | null;
  model_rank?: number | null;
}

interface ScreenResponse {
  as_of?: string;
  found: boolean;
  query?: string;
  sort_by?: string;
  universe_size?: number;
  matched_count?: number;
  graph_covered?: number | boolean;
  market_as_of?: string;
  available_at?: string;
  rows?: ScreenRow[];
  note?: string;
}

interface PortfolioHolding {
  symbol: string;
  name: string;
  weight: number;
  products: ProductRef[];
}

interface PortfolioOverlap {
  product_id: string;
  label: string;
  symbols: string[];
  weight: number;
}

interface PortfolioResponse {
  as_of?: string;
  found: boolean;
  symbols?: string[];
  weights?: number[];
  lookback?: number;
  start?: string;
  end?: string;
  observations?: number;
  metrics?: {
    cumulative_return?: number | null;
    annualized_volatility?: number | null;
    max_drawdown?: number | null;
  };
  correlations?: Array<{ left: string; right: string; value: number | null }>;
  curve?: Array<{ date: string; equity: number }>;
  holdings?: PortfolioHolding[];
  business_overlap?: PortfolioOverlap[];
  market_as_of?: string;
  available_at?: string;
  note?: string;
}

class ResearchDeskError extends Error {
  status: number;

  constructor(message: string, status = 0) {
    super(message);
    this.name = 'ResearchDeskError';
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...init?.headers,
      },
      signal: controller.signal,
    });
    const text = await response.text();
    let data: unknown = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = text;
      }
    }
    if (!response.ok) {
      const record = data && typeof data === 'object' ? data as Record<string, unknown> : null;
      const detail = record?.detail ?? record?.error ?? record?.message;
      const message = Array.isArray(detail)
        ? detail.map((item) => typeof item === 'string' ? item : JSON.stringify(item)).join('；')
        : typeof detail === 'string' ? detail : `研究接口返回 ${response.status}`;
      throw new ResearchDeskError(message, response.status);
    }
    return data as T;
  } catch (error) {
    if (error instanceof ResearchDeskError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ResearchDeskError('请求超时，请稍后重试。');
    }
    throw new ResearchDeskError('无法连接研究服务，请确认后端已启动。');
  } finally {
    window.clearTimeout(timer);
  }
}

function errText(error: unknown): string {
  return error instanceof Error ? error.message : '请求失败，请稍后重试。';
}

function dateText(value?: string | null): string {
  return value ? value.slice(0, 10) : '—';
}

function pct(value?: number | null, sign = true): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const n = value * 100;
  return `${sign && n > 0 ? '+' : ''}${n.toFixed(1)}%`;
}

function scoreText(value?: number | null): string {
  return value === null || value === undefined || Number.isNaN(value) ? '—' : value.toFixed(3);
}

function chartNumber(value: number): string {
  return Number.isFinite(value) ? value.toFixed(3) : '—';
}

export default function ResearchDesk({
  initialQuery = '',
  initialSymbols = [],
}: {
  initialQuery?: string;
  initialSymbols?: string[];
}) {
  const [queryInput, setQueryInput] = useState(initialQuery);
  const [submittedQuery, setSubmittedQuery] = useState(initialQuery.trim());
  const [sortBy, setSortBy] = useState<SortBy>('return_20d');
  const [selected, setSelected] = useState<Set<string>>(() => new Set(initialSymbols));
  const [nameCache, setNameCache] = useState<Record<string, string>>(() => (
    Object.fromEntries(initialSymbols.map((symbol) => [symbol, symbol]))
  ));
  const [notice, setNotice] = useState('');

  const screenQuery = useQuery({
    queryKey: ['research-desk-screen', submittedQuery, sortBy],
    queryFn: () => {
      const params = new URLSearchParams();
      if (submittedQuery) params.set('query', submittedQuery);
      params.set('sort_by', sortBy);
      params.set('limit', '40');
      return request<ScreenResponse>(`/stocks/screen?${params.toString()}`);
    },
    retry: 1,
  });

  const portfolioMutation = useMutation({
    mutationFn: (symbols: string[]) => request<PortfolioResponse>('/portfolio/analyze', {
      method: 'POST',
      body: JSON.stringify({ symbols, lookback: 60 }),
    }),
  });

  const rows = useMemo(() => screenQuery.data?.rows ?? [], [screenQuery.data]);
  const screen = screenQuery.data;
  const portfolio = portfolioMutation.data;
  const selectedSymbols = useMemo(() => [...selected], [selected]);

  useEffect(() => {
    if (initialSymbols.length >= 2 && initialSymbols.length <= 20) {
      portfolioMutation.mutate(initialSymbols);
    }
  }, []);

  useEffect(() => {
    const loaded = [
      ...rows.map((row) => [row.symbol, row.name] as const),
      ...(portfolio?.holdings ?? []).map((holding) => [holding.symbol, holding.name] as const),
    ];
    if (!loaded.length) return;
    setNameCache((previous) => {
      let changed = false;
      const next = { ...previous };
      loaded.forEach(([symbol, name]) => {
        if (name && next[symbol] !== name) {
          next[symbol] = name;
          changed = true;
        }
      });
      return changed ? next : previous;
    });
  }, [rows, portfolio?.holdings]);

  const drawdownSeries = useMemo(() => {
    let peak = 0;
    return (portfolio?.curve ?? []).map((point) => {
      peak = Math.max(peak, point.equity);
      return peak ? point.equity / peak - 1 : 0;
    });
  }, [portfolio?.curve]);

  const chartOption = useMemo<EChartsOption>(() => ({
    animationDuration: 250,
    grid: { left: 44, right: 54, top: 34, bottom: 34 },
    legend: {
      top: 0,
      right: 2,
      itemWidth: 16,
      itemHeight: 3,
      textStyle: { color: '#64748b', fontSize: 13 },
      data: ['等权组合', '回撤'],
    },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (value) => typeof value === 'number' ? value.toFixed(4) : String(value ?? '—'),
      textStyle: { fontSize: 13 },
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: (portfolio?.curve ?? []).map((point) => point.date),
      axisLine: { lineStyle: { color: '#dbe3eb' } },
      axisTick: { show: false },
      axisLabel: { color: '#64748b', fontSize: 13, formatter: (value: string) => value.slice(5) },
    },
    yAxis: [
      {
        type: 'value',
        name: '净值',
        nameTextStyle: { color: '#64748b', fontSize: 13 },
        splitLine: { lineStyle: { color: '#eef2f6' } },
        axisLabel: { color: '#64748b', fontSize: 13 },
      },
      {
        type: 'value',
        name: '回撤',
        nameTextStyle: { color: '#64748b', fontSize: 13 },
        splitLine: { show: false },
        axisLabel: { color: '#64748b', fontSize: 13, formatter: (value: number) => `${(value * 100).toFixed(0)}%` },
      },
    ],
    series: [
      {
        name: '等权组合',
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 2, color: '#b07a25' },
        data: (portfolio?.curve ?? []).map((point) => point.equity),
      },
      {
        name: '回撤',
        type: 'line',
        yAxisIndex: 1,
        showSymbol: false,
        lineStyle: { width: 1.4, color: '#9a4c45' },
        areaStyle: { color: 'rgba(154, 76, 69, .08)' },
        data: drawdownSeries,
      },
    ],
  }), [portfolio?.curve, drawdownSeries]);

  const submitSearch = (event?: FormEvent) => {
    event?.preventDefault();
    setNotice('');
    setSubmittedQuery(queryInput.trim());
    portfolioMutation.reset();
  };

  const toggleSymbol = (symbol: string) => {
    setNotice('');
    portfolioMutation.reset();
    setSelected((previous) => {
      const next = new Set(previous);
      if (next.has(symbol)) {
        next.delete(symbol);
      } else if (next.size >= 20) {
        setNotice('最多选择 20 只股票。');
        return previous;
      } else {
        next.add(symbol);
      }
      return next;
    });
  };

  const removeSymbol = (symbol: string) => {
    setNotice('');
    portfolioMutation.reset();
    setSelected((previous) => {
      if (!previous.has(symbol)) return previous;
      const next = new Set(previous);
      next.delete(symbol);
      return next;
    });
  };

  const clearSelection = () => {
    setNotice('');
    portfolioMutation.reset();
    setSelected(new Set());
  };

  const analyze = () => {
    if (selected.size < 2 || selected.size > 20) {
      setNotice('请选择 2–20 只股票。');
      return;
    }
    setNotice('');
    portfolioMutation.mutate(selectedSymbols);
  };

  const examples = ['光模块', 'CPU', '服务器'];
  const screenError = screenQuery.isError ? errText(screenQuery.error) : '';
  const portfolioError = portfolioMutation.isError ? errText(portfolioMutation.error) : '';
  const asOf = screen?.as_of ?? portfolio?.as_of;
  const marketAsOf = screen?.market_as_of ?? portfolio?.market_as_of;
  const coverage = typeof screen?.graph_covered === 'number'
    ? `${screen.graph_covered} 家`
    : screen?.graph_covered ? '有记录' : '无记录';

  return (
    <div className="research-desk-page">
      <header className="research-desk-header">
        <div>
          <span className="research-desk-kicker">股票研究</span>
          <h1>AI 产业股票研究</h1>
          <p>查阅公司业务与财报依据，比较市场表现，检查组合的共同业务和价格风险。</p>
        </div>
        <div className="research-desk-asof">
          <span>数据截至</span>
          <strong>{dateText(marketAsOf)}</strong>
          <small>结果可用 {dateText(screen?.available_at ?? portfolio?.available_at)}</small>
        </div>
      </header>

      <form className="research-desk-search" onSubmit={submitSearch}>
        <Search size={17} />
        <input
          value={queryInput}
          onChange={(event) => setQueryInput(event.target.value)}
          placeholder="搜索业务或产品，例如光模块、CPU、服务器"
          aria-label="搜索业务或产品"
        />
        <button type="submit" className="research-desk-primary">筛选</button>
      </form>
      <div className="research-desk-search-meta">
        <span>示例：{examples.map((item) => (
          <button type="button" key={item} onClick={() => setQueryInput(item)}>{item}</button>
        ))}</span>
        <span className="research-desk-count">
          {screen ? `匹配 ${screen.matched_count ?? rows.length} 家 / 股票池 ${screen.universe_size ?? '—'}` : '股票池加载中'}
        </span>
        <label className="research-desk-sort">
          <SlidersHorizontal size={14} />
          <span>排序</span>
          <select value={sortBy} onChange={(event) => { setSortBy(event.target.value as SortBy); portfolioMutation.reset(); }}>
            <option value="return_20d">20日涨跌</option>
            <option value="return_60d">60日涨跌</option>
            <option value="volatility_annualized">年化波动</option>
            <option value="model_score">模型得分</option>
            <option value="name">公司名称</option>
          </select>
        </label>
      </div>

      <div className="research-desk-selection">
        <div className="research-desk-selection-main">
          <div className="research-desk-selection-title">
            <strong>组合检查</strong>
            <span>已选 {selected.size} 只 · 可选 2–20 只 · 默认等权</span>
            {notice ? <em>{notice}</em> : null}
          </div>
          {selected.size ? (
            <div className="research-desk-chips" aria-label="已选公司">
              {selectedSymbols.map((symbol) => {
                const name = nameCache[symbol] || symbol;
                return (
                  <span className="research-desk-chip" key={symbol}>
                    <span className="research-desk-chip-name" title={`${name} ${symbol}`}>{name}</span>
                    {name !== symbol ? <small>{symbol}</small> : null}
                    <button
                      type="button"
                      className="research-desk-chip-remove"
                      aria-label={`从组合移除 ${name}`}
                      onClick={() => removeSymbol(symbol)}
                    >
                      <X size={12} />
                    </button>
                  </span>
                );
              })}
            </div>
          ) : (
            <p className="research-desk-selection-empty">选择 2–20 只股票查看组合表现；切换筛选不会清空已选。</p>
          )}
        </div>
        <div className="research-desk-selection-actions">
          <button
            type="button"
            className="research-desk-ghost"
            disabled={!selected.size || portfolioMutation.isPending}
            onClick={clearSelection}
          >
            清空选择
          </button>
          <button
            type="button"
            className="research-desk-primary"
            disabled={selected.size < 2 || selected.size > 20 || portfolioMutation.isPending}
            onClick={analyze}
          >
            {portfolioMutation.isPending ? '计算中…' : '分析组合'}
          </button>
        </div>
      </div>

      {screenError ? (
        <div className="research-desk-state research-desk-state-error">
          <AlertCircle size={18} />
          <div><strong>筛选结果加载失败</strong><span>{screenError}</span></div>
          <button type="button" className="research-desk-ghost" onClick={() => screenQuery.refetch()}><RefreshCw size={14} /> 重试</button>
        </div>
      ) : screenQuery.isLoading ? (
        <div className="research-desk-state"><RefreshCw size={16} className="research-desk-spin" /> 正在读取筛选结果…</div>
      ) : !screen?.found ? (
        <div className="research-desk-state">
          <AlertCircle size={18} />
          <div><strong>暂无可用的市场结果</strong><span>{screen?.note ?? '当前查询没有可发布的数据；请等待行情快照更新。'}</span></div>
        </div>
      ) : rows.length === 0 ? (
        <div className="research-desk-state">
          <Search size={18} />
          <div><strong>没有匹配的公司</strong><span>换一个业务或产品词，或清空搜索查看全部股票。</span></div>
        </div>
      ) : (
        <section className="research-desk-table-panel">
          <div className="research-desk-table-head">
            <div><strong>股票列表</strong><span>{submittedQuery ? `业务：${submittedQuery}` : '全部股票'} · 点击行选择</span></div>
            <span className="research-desk-graph-coverage">图谱记录：{coverage}</span>
          </div>
          <div className="research-desk-table-wrap">
            <table className="research-desk-table">
              <thead>
                <tr>
                  <th className="research-desk-check" />
                  <th>公司</th>
                  <th>业务 / 产品</th>
                  <th className="num">20日涨跌</th>
                  <th className="num">60日涨跌</th>
                  <th className="num">年化波动</th>
                  <th className="num">模型排序</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const isSelected = selected.has(row.symbol);
                  return (
                    <tr key={row.symbol} className={isSelected ? 'selected' : ''}>
                      <td className="research-desk-check">
                        <button
                          type="button"
                          className={`research-desk-checkbox ${isSelected ? 'checked' : ''}`}
                          aria-label={`${isSelected ? '取消选择' : '选择'} ${row.name}`}
                          aria-pressed={isSelected}
                          onClick={() => toggleSymbol(row.symbol)}
                        >
                          {isSelected ? <Check size={13} /> : null}
                        </button>
                      </td>
                      <td>
                        <div className="research-desk-company">
                          <strong>{row.name}</strong>
                          <span>{row.symbol}{row.segment ? ` · ${row.segment}` : ''}</span>
                        </div>
                      </td>
                      <td>
                        <div className="research-desk-products">
                          {row.matched_products?.length ? row.matched_products.map((product) => (
                            <span key={product.id}>{product.label}</span>
                          )) : row.matched_industries?.length ? row.matched_industries.map((industry) => (
                            <span key={industry.id}>行业：{industry.label}</span>
                          )) : row.graph_covered ? <span>未记录匹配产品</span> : <span className="research-desk-uncovered">图谱无记录</span>}
                          {row.evidence?.length ? (
                            <details className="research-desk-evidence">
                              <summary>证据 {row.evidence.length}</summary>
                              <div>
                                {row.evidence.map((item) => (
                                  <div className="research-desk-evidence-item" key={item.source_id}>
                                    <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
                                    <span>{item.published_at ? dateText(item.published_at) : '日期未知'}</span>
                                    {item.quote ? <p>{item.quote}</p> : null}
                                  </div>
                                ))}
                              </div>
                            </details>
                          ) : null}
                        </div>
                      </td>
                      <td className="num">{pct(row.metrics?.return_20d)}</td>
                      <td className="num">{pct(row.metrics?.return_60d)}</td>
                      <td className="num">{pct(row.metrics?.volatility_annualized, false)}</td>
                      <td className="num">
                        <div className="research-desk-model">
                          <strong>{row.model_rank === null || row.model_rank === undefined ? '—' : `#${row.model_rank}`}</strong>
                          <span>{scoreText(row.model_score)}</span>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="research-desk-portfolio">
        <div className="research-desk-section-head">
          <div><span className="research-desk-kicker">组合检查</span><h2>等权组合回顾</h2></div>
          {portfolio?.start && portfolio?.end ? <span className="research-desk-range">{dateText(portfolio.start)} 至 {dateText(portfolio.end)} · {portfolio.observations ?? '—'} 个交易日</span> : null}
        </div>

        {portfolioError ? (
          <div className="research-desk-state research-desk-state-error"><AlertCircle size={18} /><span>{portfolioError}</span><button type="button" className="research-desk-ghost" onClick={analyze}><RefreshCw size={14} /> 重试</button></div>
        ) : !portfolio ? (
          <div className="research-desk-state"><span>选择 2–20 只股票后点击“分析组合”，查看实际收益、波动、回撤与相关性。</span></div>
        ) : !portfolio.found ? (
          <div className="research-desk-state"><AlertCircle size={18} /><span>{portfolio.note ?? '该组合没有足够的共同价格日。'}</span></div>
        ) : (
          <div className="research-desk-portfolio-body">
            <div className="research-desk-metrics">
              <div><span>累计收益</span><strong>{pct(portfolio.metrics?.cumulative_return)}</strong><small>区间表现</small></div>
              <div><span>年化波动</span><strong>{pct(portfolio.metrics?.annualized_volatility, false)}</strong><small>252日年化</small></div>
              <div><span>最大回撤</span><strong>{pct(portfolio.metrics?.max_drawdown)}</strong><small>样本内</small></div>
              <div><span>持仓</span><strong>{portfolio.holdings?.length ?? selected.size}</strong><small>固定初始权重</small></div>
            </div>
            <div className="research-desk-portfolio-grid">
              <div className="research-desk-chart-card">
                <div className="research-desk-card-head"><h3>组合净值与回撤</h3><span>初始净值 1</span></div>
                <EChart option={chartOption} className="research-desk-chart" />
                <p className="research-desk-note">{portfolio.observations ?? 0} 个交易日 · 初始等权买入持有</p>
              </div>
              <div className="research-desk-side-card">
                <h3>相关系数</h3>
                <div className="research-desk-corr">
                  {(portfolio.correlations ?? []).slice(0, 12).map((item) => (
                    <div key={`${item.left}-${item.right}`}>
                      <span>{item.left} / {item.right}</span>
                      <strong>{item.value === null ? '—' : item.value.toFixed(3)}</strong>
                    </div>
                  ))}
                  {!portfolio.correlations?.length ? <p>共同价格日不足，暂无可计算相关性。</p> : null}
                </div>
              </div>
            </div>
            <div className="research-desk-bottom-grid">
              <div className="research-desk-side-card">
                <h3>持仓</h3>
                <div className="research-desk-holdings">
                  {(portfolio.holdings ?? []).map((holding) => (
                    <div key={holding.symbol}>
                      <span><strong>{holding.name}</strong><small>{holding.symbol}</small></span>
                      <b>{pct(holding.weight, false)}</b>
                    </div>
                  ))}
                </div>
              </div>
              <div className="research-desk-side-card">
                <h3>共同业务产品</h3>
                <div className="research-desk-overlap">
                  {(portfolio.business_overlap ?? []).map((item) => (
                    <div key={item.product_id}>
                      <span>{item.label}</span>
                      <strong>{item.symbols.join(' · ')}</strong>
                      <small>相关持仓权重 {pct(item.weight, false)}</small>
                    </div>
                  ))}
                  {!portfolio.business_overlap?.length ? <p>所选公司没有匹配到共同产品。</p> : null}
                </div>
                <p className="research-desk-note">权重和为产品关联持仓权重，不代表收入占比。</p>
              </div>
            </div>
            {portfolio.note ? <p className="research-desk-note">{portfolio.note}</p> : null}
          </div>
        )}
      </section>
      <BusinessGraph symbols={selectedSymbols} query={submittedQuery} />
    </div>
  );
}
