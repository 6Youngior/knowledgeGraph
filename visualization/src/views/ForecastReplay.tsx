import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  ArrowDownRight, CalendarDays, ChevronDown, Clock3, Eye, EyeOff, Loader2, TrendingUp,
} from 'lucide-react';
import { api, errorMessage } from '../api';
import { ForecastChart, formatForecastPercent } from '../components/ForecastChart';
import { ForecastEvidence } from '../components/ForecastEvidence';
import { ReplayTimeline } from '../components/ReplayTimeline';
import { useDebounced } from '../hooks/useDebounced';
import { formatDate } from '../lib/format';
import type { ForecastPrediction } from '../types';

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

function boundedHorizon(value: number | undefined): number {
  return value && Number.isInteger(value) && value > 0 && value <= 20 ? value : 5;
}

function metricTone(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value === 0) return '';
  return value > 0 ? 'positive' : 'negative';
}

function finiteText(value: number | null | undefined, digits: number) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—';
}

function LoadingState() {
  return (
    <div className="forecast-panel forecast-empty forecast-loading" role="status">
      <Loader2 size={22} className="spin" aria-hidden="true" />
      <p>正在加载这一交易日的预测…</p>
    </div>
  );
}

function ErrorState({ title, error, onRetry }: { title: string; error: unknown; onRetry: () => void }) {
  return (
    <div className="forecast-panel forecast-empty forecast-error" role="alert">
      <strong>{title}</strong>
      <p>{errorMessage(error)}</p>
      <button className="forecast-secondary" type="button" onClick={onRetry}>重试</button>
    </div>
  );
}


const RANKING_PREVIEW = 5;

function RankTrace({ points, horizon, extent }: { points: (number | null)[]; horizon: number; extent: number }) {
  let previousAvailable = true;
  let last = { x: 2, y: 13 };
  let path = 'M2 13';
  for (let index = 0; index < horizon; index += 1) {
    const value = points[index];
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      previousAvailable = false;
      continue;
    }
    last = { x: (index + 1) * 56 / horizon + 2, y: 13 - value / extent * 10 };
    path += `${previousAvailable ? ' L' : ' M'}${last.x.toFixed(2)} ${last.y.toFixed(2)}`;
    previousAvailable = true;
  }
  return (
    <svg className="forecast-rank-trace" width="60" height="26" viewBox="0 0 60 26" aria-hidden="true">
      <path className="forecast-trace-zero" d="M2 13H58" />
      <path className="forecast-trace-line" d={path} />
      <circle cx={last.x} cy={last.y} r="2" />
    </svg>
  );
}

function Ranking({ predictions, selected, horizon, comparable, actuals, onSelect }: {
  predictions: ForecastPrediction[];
  selected: string;
  horizon: number;
  comparable: boolean;
  actuals?: Map<string, number | null | undefined>;
  onSelect: (symbol: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const shown = expanded ? predictions : predictions.slice(0, RANKING_PREVIEW);
  const extent = Math.max(1, ...shown.flatMap(({ forecast_pct }) => (forecast_pct ?? [])
    .map((value) => typeof value === 'number' && Number.isFinite(value) ? Math.abs(value) : 0)));
  return (
    <section className="forecast-panel forecast-ranking" aria-labelledby="forecast-ranking-title">
      <div className="forecast-panel-head">
        <h2 id="forecast-ranking-title">五日强弱榜</h2>
        <p><span>{predictions.length} 只股票</span><span>{comparable ? `第 ${horizon} 日累计预测` : '按模型得分排序'}</span></p>
      </div>
      <ol className="forecast-ranking-list" id="forecast-ranked-stocks">
        {shown.map((prediction, index) => {
          const pct = comparable ? prediction.forecast_pct?.[horizon - 1] : undefined;
          const hasPct = typeof pct === 'number' && Number.isFinite(pct);
          const rank = prediction.rank ?? index + 1;
          const actual = actuals?.get(prediction.symbol);
          return (
            <li key={prediction.symbol}>
              <button
                type="button"
                className={'forecast-ranked-stock' + (prediction.symbol === selected ? ' active' : '') + (actuals ? ' revealed' : '')}
                aria-pressed={prediction.symbol === selected}
                onClick={() => onSelect(prediction.symbol)}
              >
                <span className="forecast-rank-number">{String(rank).padStart(2, '0')}</span>
                <span className="forecast-stock-name"><strong>{prediction.name}</strong><small>{prediction.symbol}</small></span>
                {!actuals && hasPct && prediction.forecast_pct ? <RankTrace points={prediction.forecast_pct} horizon={horizon} extent={extent} /> : null}
                <span className="forecast-stock-metric">
                  <strong className={metricTone(pct)}>{hasPct ? formatForecastPercent(pct) : finiteText(prediction.score, 3)}</strong>
                  {actuals ? <small>{hasPct ? '预测' : '模型得分'}</small> : null}
                </span>
                {actuals ? (
                  <span className="forecast-stock-metric forecast-stock-actual">
                    <strong className={metricTone(actual)}>{formatForecastPercent(actual)}</strong>
                    <small>实际</small>
                  </span>
                ) : null}
              </button>
            </li>
          );
        })}
      </ol>
      {predictions.length > RANKING_PREVIEW ? (
        <button
          className="forecast-expand"
          type="button"
          aria-controls="forecast-ranked-stocks"
          aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}
        >
          {expanded ? '仅看前五' : '查看全部 ' + predictions.length + ' 只'}<ChevronDown size={15} aria-hidden="true" />
        </button>
      ) : null}
    </section>
  );
}

const TEST_MODELS = {
  price_volume: '量价模型',
  with_graph: '量价 + 图谱同行',
  equal_weight: '同池等权',
  momentum_20d: '20 日动量',
} as const;

function Comparison() {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ['forecast', 'evaluation'],
    queryFn: api.forecastEvaluation,
    enabled: open,
    staleTime: 60000,
  });
  const evaluation = query.data?.evaluation;
  const backtest = evaluation?.backtest;
  const rows = Object.entries(TEST_MODELS).flatMap(([key, label]) => {
    const result = backtest?.summary?.[key];
    return result ? [{ label, result, metrics: evaluation?.metrics?.[key] }] : [];
  });
  return (
    <section className="forecast-panel forecast-comparison" aria-labelledby="forecast-comparison-title">
      <div className="forecast-panel-head">
        <div>
          <h2 id="forecast-comparison-title">历史区间对照</h2>
          <p>{open && backtest ? backtest.start + ' — ' + backtest.end + ' · 收益已扣模拟交易费用' : '独立评测区间的组合结果'}</p>
        </div>
        <button
          className="forecast-secondary"
          type="button"
          aria-expanded={open}
          aria-controls="forecast-comparison-result"
          onClick={() => setOpen((value) => !value)}
        >
          {open ? '收起对照' : '查看对照'}<ChevronDown size={14} aria-hidden="true" />
        </button>
      </div>
      {open ? (
        <div id="forecast-comparison-result">
          {query.isLoading ? <div className="forecast-empty" role="status">正在读取对照结果…</div> : null}
          {query.isError ? <ErrorState title="无法读取对照结果" error={query.error} onRetry={query.refetch} /> : null}
          {query.isSuccess && rows.length === 0 ? <div className="forecast-empty">暂无已发布的区间对照。</div> : null}
          {rows.length ? (
            <table>
              <thead><tr><th scope="col">方案</th><th scope="col">区间净收益</th><th scope="col">最大回撤</th><th scope="col">排序相关性</th></tr></thead>
              <tbody>
                {rows.map(({ label, result, metrics }) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{formatForecastPercent(result.net_return_pct)}</td>
                    <td>{formatForecastPercent(result.max_drawdown_pct)}</td>
                    <td>{finiteText(metrics?.rank_ic_mean, 3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function ForecastSession({ asOf, fallbackHorizon }: { asOf: string; fallbackHorizon: number }) {
  const [symbol, setSymbol] = useState(() => new URLSearchParams(window.location.search).get('symbol') ?? '');
  const [scope, setScope] = useState(() => {
    const symbols = new URLSearchParams(window.location.search).get('symbols') ?? '';
    return [...new Set(symbols.split(',').filter((ticker) => /^\d{6}\.(SH|SZ)$/.test(ticker)))].slice(0, 12);
  });
  const [revealed, setRevealed] = useState(false);
  const [showBaseline, setShowBaseline] = useState(false);
  const forecastQuery = useQuery({
    queryKey: ['forecast', asOf],
    queryFn: () => api.forecast(asOf),
    staleTime: 60000,
  });
  const snapshot = forecastQuery.data?.as_of === asOf ? forecastQuery.data : undefined;
  const hasPredictions = !!snapshot?.predictions?.length;
  const outcomeAvailable = snapshot?.outcome_available !== false;
  const outcomeQuery = useQuery({
    queryKey: ['forecast', asOf, 'outcome'],
    queryFn: () => api.forecastOutcome(asOf),
    enabled: revealed && hasPredictions && outcomeAvailable,
    retry: false,
    staleTime: 60000,
  });
  const predictions = useMemo(() => {
    const all = snapshot?.predictions ?? [];
    const rows = scope.length ? all.filter((row) => scope.includes(row.symbol)) : all;
    return rows.every((row) => typeof row.rank === 'number')
      ? [...rows].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0))
      : rows;
  }, [snapshot, scope]);
  const prediction = predictions.find((item) => item.symbol === symbol) ?? predictions[0];
  const researchGroup = scope.length ? predictions.map((row) => row.symbol) : [];
  const focusedSymbol = !scope.length && prediction && !snapshot?.predictions.slice(0, 3).includes(prediction)
    ? prediction.symbol : '';
  const ownGraph = !!focusedSymbol || researchGroup.length > 0;
  const graphQuery = useQuery({
    queryKey: ['forecast', asOf, 'graph', focusedSymbol, researchGroup],
    queryFn: async () => researchGroup.length
      ? api.stockBusinessContext(asOf, researchGroup)
      : (await api.forecast(asOf, focusedSymbol)).graph ?? null,
    enabled: ownGraph,
    staleTime: 60000,
  });

  if (forecastQuery.isLoading) return <LoadingState />;
  if (forecastQuery.isError) return <ErrorState title="无法读取预测" error={forecastQuery.error} onRetry={forecastQuery.refetch} />;
  const missing = scope.filter((ticker) => !predictions.some((row) => row.symbol === ticker));
  const clearScope = () => {
    setScope([]);
    const url = new URL(window.location.href);
    url.searchParams.delete('symbols');
    window.history.replaceState({}, '', url);
  };
  const selection = scope.length ? (
    <div className="forecast-selection" role="status">
      <span>本次研究 {scope.length} 只股票{missing.length ? ` · 暂无预测 ${missing.join('、')}` : ' · 沿用全池排名'}</span>
      <button className="forecast-link" type="button" onClick={clearScope}>查看全股票池</button>
    </div>
  ) : null;
  if (!snapshot || !prediction) {
    return (
      <>
        {selection}
        <div className="forecast-panel forecast-empty">
          <TrendingUp size={23} aria-hidden="true" />
          <strong>{scope.length ? '所选股票在这一天暂无预测。' : '这个交易日没有可展示的预测。'}</strong>
          <p>在时间轴上选择其他交易日。</p>
        </div>
      </>
    );
  }

  const horizon = snapshot.horizon ? boundedHorizon(snapshot.horizon) : fallbackHorizon;
  const outcome = revealed && outcomeQuery.data?.as_of === asOf ? outcomeQuery.data : undefined;
  const sameBasis = snapshot.basis === 'as_of_close';
  const finalForecast = sameBasis ? prediction.forecast_pct?.[horizon - 1] : null;
  const actualCompatible = sameBasis && (!outcome?.basis || outcome.basis === snapshot.basis);
  const actual = outcome?.outcomes.find((item) => item.symbol === prediction.symbol);
  const actuals = actualCompatible && outcome ? new Map(outcome.outcomes.map((item) => [item.symbol, item.actual_pct[horizon - 1]])) : undefined;
  const finalActual = actual?.actual_pct[horizon - 1];
  const history = snapshot.history?.find((item) => item.symbol === prediction.symbol);
  const hasBaseline = sameBasis && prediction.price_volume_forecast_pct?.some((value) => (
    typeof value === 'number' && Number.isFinite(value)
  ));
  const onSelect = (nextSymbol: string) => {
    setSymbol(nextSymbol);
    const url = new URL(window.location.href);
    url.searchParams.set('symbol', nextSymbol);
    window.history.replaceState({}, '', url);
  };

  return (
    <>
      {selection}
      <div className="forecast-workspace">
          <section className="forecast-panel forecast-market" aria-labelledby="forecast-chart-title">
            <div className="forecast-panel-head">
              <div className="forecast-security">
                <p className="forecast-ticker">{prediction.symbol}</p>
                <h2 id="forecast-chart-title">{prediction.name}</h2>
              </div>
              <dl className="forecast-market-stats" aria-live="polite">
                <div className="forecast-estimate">
                  <dt>{sameBasis ? `第 ${horizon} 日预测` : '模型得分'}</dt>
                  <dd>{sameBasis ? formatForecastPercent(finalForecast) : finiteText(prediction.score, 3)}</dd>
                </div>
                {actualCompatible && typeof finalActual === 'number' && Number.isFinite(finalActual) ? (
                  <div className="forecast-result"><dt>第 {horizon} 日实际</dt><dd>{formatForecastPercent(finalActual)}</dd></div>
                ) : null}
              </dl>
            </div>
            <ForecastChart
              asOf={asOf}
              horizon={horizon}
              history={history}
              prediction={prediction}
              forecastDates={snapshot.forecast_dates}
              actualDates={actualCompatible ? outcome?.dates : undefined}
              actualPct={actualCompatible ? actual?.actual_pct : undefined}
              comparable={sameBasis}
              showBaseline={hasBaseline && showBaseline}
            />
            <div className="forecast-market-foot" aria-live="polite">
              {outcomeAvailable ? <button
                className={revealed ? 'forecast-secondary' : 'forecast-primary'}
                disabled={outcomeQuery.isFetching}
                type="button"
                aria-pressed={revealed}
                onClick={() => setRevealed((value) => !value)}
              >
                {revealed ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
                {revealed ? '收起实际走势' : '揭晓实际走势'}
              </button> : <span><Clock3 size={15} aria-hidden="true" />归档行情暂无五日结果</span>}
              {hasBaseline ? (
                <label className="forecast-baseline-toggle">
                  <input type="checkbox" checked={showBaseline} onChange={(event) => setShowBaseline(event.target.checked)} />
                  叠加量价基线
                </label>
              ) : null}
              {revealed && outcomeQuery.isFetching ? <span><Loader2 size={14} className="spin" aria-hidden="true" />正在读取实际走势…</span> : null}
              {revealed && outcomeQuery.isError ? (
                <span className="forecast-result-error">{errorMessage(outcomeQuery.error)}
                  <button className="forecast-link" type="button" onClick={() => outcomeQuery.refetch()}>重试</button>
                </span>
              ) : null}
              {outcome && !actual ? <span>这只股票没有已录入的实际走势。</span> : null}
              {outcome && actual && !actualCompatible ? <span>实际涨跌采用不同的起点，单列结果。</span> : null}
              <a className="forecast-evidence-jump" href="#forecast-graph-title">查看同行与财报 <ArrowDownRight size={15} aria-hidden="true" /></a>
            </div>
          </section>
        <Ranking predictions={predictions} selected={prediction.symbol} horizon={horizon} comparable={sameBasis} actuals={actuals} onSelect={onSelect} />
      </div>
      {ownGraph && graphQuery.isError
        ? <ErrorState title="无法读取公司业务关系" error={graphQuery.error} onRetry={graphQuery.refetch} />
        : ownGraph && graphQuery.isLoading
          ? <div className="forecast-panel forecast-empty" role="status"><Loader2 size={20} className="spin" aria-hidden="true" />正在读取业务图谱…</div>
          : <ForecastEvidence key={prediction.symbol} graph={ownGraph ? graphQuery.data ?? undefined : snapshot.graph}
              prediction={prediction} asOf={asOf} scoped={researchGroup.length > 0} />}
    </>
  );
}

export default function ForecastReplay() {
  const [requestedDay, setRequestedDay] = useState(() => new URLSearchParams(window.location.search).get('date') ?? '');
  const calendarQuery = useQuery({
    queryKey: ['forecast', 'dates'],
    queryFn: api.forecastDates,
    staleTime: 60000,
  });
  const calendar = calendarQuery.data;
  const dates = useMemo(() => [...new Set(calendar?.dates?.filter((date) => ISO_DAY.test(date)) ?? [])].sort(), [calendar]);
  const latest = calendar?.latest && dates.includes(calendar.latest) ? calendar.latest : dates.at(-1);
  const selected = requestedDay && dates.includes(requestedDay) ? requestedDay : latest ?? '';
  const renderDay = useDebounced(selected, 150);
  const horizon = boundedHorizon(calendar?.horizon);

  useEffect(() => {
    if (!selected) return;
    const url = new URL(window.location.href);
    url.searchParams.set('date', selected);
    window.history.replaceState({}, '', url);
  }, [selected]);

  const selectDay = (day: string) => {
    if (day === selected) return;
    const url = new URL(window.location.href);
    url.searchParams.delete('symbol');
    window.history.replaceState({}, '', url);
    setRequestedDay(day);
  };

  return (
    <div className="forecast-page">
      <header className="forecast-caption">
        <h1>AI 股票五日预测</h1>
        {calendar?.market_as_of ? <p>行情截至 <time dateTime={calendar.market_as_of}>{formatDate(calendar.market_as_of)}</time></p> : null}
      </header>
      {calendarQuery.isLoading ? <LoadingState /> : null}
      {calendarQuery.isError ? <ErrorState title="无法读取交易日" error={calendarQuery.error} onRetry={calendarQuery.refetch} /> : null}
      {calendar && latest && selected ? (
        <>
          {requestedDay && requestedDay !== selected ? (
            <p className="forecast-date-notice" role="status">{requestedDay} 暂无预测，已切换到最近可用交易日。</p>
          ) : null}
          <ReplayTimeline dates={dates} selected={selected} latest={latest} onSelect={selectDay} />
          {renderDay === selected ? <ForecastSession key={selected} asOf={selected} fallbackHorizon={horizon} /> : <LoadingState />}
          <Comparison />
        </>
      ) : null}
      {calendar && !latest ? (
        <div className="forecast-panel forecast-empty">
          <CalendarDays size={23} aria-hidden="true" />
          <strong>暂无已发布的预测。</strong>
          <p>可用交易日会在预测结果发布后显示。</p>
        </div>
      ) : null}
    </div>
  );
}
