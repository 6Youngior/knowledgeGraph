import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Activity, CalendarDays, ChevronDown, ChevronLeft, ChevronRight, Clock3,
  Eye, EyeOff, Loader2, TrendingUp,
} from 'lucide-react';
import { api, errorMessage } from '../api';
import { ForecastChart, formatForecastPercent } from '../components/ForecastChart';
import { ForecastEvidence } from '../components/ForecastEvidence';
import { useDebounced } from '../hooks/useDebounced';
import { formatDate } from '../lib/format';
import type { ForecastPrediction } from '../types';

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const EXAMPLE_DAY = '2026-01-06';

function shortDay(date: string) {
  return date.slice(5).replace('-', '/');
}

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

function TradingDayControl({ dates, selected, latest, onSelect }: {
  dates: string[];
  selected: string;
  latest: string;
  onSelect: (date: string) => void;
}) {
  const index = dates.indexOf(selected);
  const [month, setMonth] = useState(selected.slice(0, 7));
  const [year, monthNumber] = month.split('-').map(Number);
  const days = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  const gaps = (new Date(`${month}-01T00:00:00Z`).getUTCDay() + 6) % 7;
  const daysWithForecasts = useMemo(() => new Set(dates), [dates]);
  useEffect(() => setMonth(selected.slice(0, 7)), [selected]);

  function shiftMonth(amount: number) {
    setMonth(new Date(Date.UTC(year, monthNumber - 1 + amount, 1)).toISOString().slice(0, 7));
  }

  return (
    <section className="forecast-calendar" aria-label="选择预测交易日">
      <div className="forecast-calendar-head">
        <h2>{selected === latest ? '最新预测' : '历史回放'}</h2>
        <button className="forecast-latest" type="button" onClick={() => onSelect(selected === latest ? EXAMPLE_DAY : latest)}
          hidden={selected === latest && !daysWithForecasts.has(EXAMPLE_DAY)}>
          {selected === latest ? '试一次回放' : '回到最新'}
        </button>
      </div>
      <div className="forecast-calendar-actions">
        <button type="button" disabled={index < 1} onClick={() => onSelect(dates[index - 1])} aria-label="上一个交易日"><ChevronLeft size={17} /></button>
          <select aria-label="选择历史交易日" value={selected} onChange={(event) => onSelect(event.target.value)}>
            {dates.map((date) => <option key={date} value={date}>{date}</option>)}
          </select>
        <button type="button" disabled={index === dates.length - 1} onClick={() => onSelect(dates[index + 1])} aria-label="下一个交易日"><ChevronRight size={17} /></button>
      </div>
      <div className="forecast-month">
        <div className="forecast-month-head">
          <button type="button" aria-label="上个月" disabled={month <= dates[0].slice(0, 7)} onClick={() => shiftMonth(-1)}><ChevronLeft size={14} /></button>
          <strong aria-live="polite">{year} 年 {monthNumber} 月</strong>
          <button type="button" aria-label="下个月" disabled={month >= latest.slice(0, 7)} onClick={() => shiftMonth(1)}><ChevronRight size={14} /></button>
        </div>
        <div className="forecast-month-grid">
          {[...'一二三四五六日'].map((day) => <span className="forecast-weekday" key={day}>{day}</span>)}
          {Array.from({ length: gaps }, (_, gap) => <span aria-hidden="true" key={`gap-${gap}`} />)}
          {Array.from({ length: days }, (_, i) => {
            const date = `${month}-${String(i + 1).padStart(2, '0')}`;
            return <button type="button" key={date} aria-label={date} aria-current={date === selected ? 'date' : undefined}
              disabled={!daysWithForecasts.has(date)} onClick={() => onSelect(date)}>{i + 1}</button>;
          })}
        </div>
      </div>
      <div className="forecast-timeline">
          <label htmlFor="forecast-date-range">交易日时间轴</label>
          <input
            id="forecast-date-range"
            type="range"
            aria-label="交易日时间轴"
            aria-valuetext={selected}
            min={0}
            max={dates.length - 1}
            step={1}
            value={index}
            disabled={dates.length === 1}
            onChange={(event) => onSelect(dates[Number(event.target.value)])}
          />
          <div className="forecast-timeline-days"><span>{shortDay(dates[0])}</span><span>{shortDay(latest)}</span></div>
      </div>
    </section>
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
  const shown = expanded ? predictions : predictions.slice(0, 3);
  return (
    <section className="forecast-panel forecast-ranking" aria-labelledby="forecast-ranking-title">
      <div className="forecast-panel-head">
        <div>
          <h2 id="forecast-ranking-title">五日强弱榜</h2>
          <p>{comparable ? '按五日累计预测排序' : '按模型得分排序'}</p>
        </div>
        <span className="forecast-panel-meta">{predictions.length} 只股票</span>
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
                <ChevronRight className="forecast-stock-arrow" size={17} aria-hidden="true" />
              </button>
            </li>
          );
        })}
      </ol>
      {predictions.length > 3 ? (
        <button
          className="forecast-expand"
          type="button"
          aria-controls="forecast-ranked-stocks"
          aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}
        >
          {expanded ? '仅看前三' : '查看全部 ' + predictions.length + ' 只'}<ChevronDown size={15} aria-hidden="true" />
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
          <h2 id="forecast-comparison-title"><Activity size={17} aria-hidden="true" />历史区间对照</h2>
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
    const rows = snapshot?.predictions ?? [];
    return rows.every((row) => typeof row.rank === 'number')
      ? [...rows].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0))
      : rows;
  }, [snapshot]);
  const prediction = predictions.find((item) => item.symbol === symbol) ?? predictions[0];
  const focusedSymbol = prediction && !predictions.slice(0, 3).includes(prediction) ? prediction.symbol : '';
  const graphQuery = useQuery({
    queryKey: ['forecast', asOf, 'graph', focusedSymbol],
    queryFn: async () => (await api.forecast(asOf, focusedSymbol)).graph ?? null,
    enabled: !!focusedSymbol,
    staleTime: 60000,
  });

  if (forecastQuery.isLoading) return <LoadingState />;
  if (forecastQuery.isError) return <ErrorState title="无法读取预测" error={forecastQuery.error} onRetry={forecastQuery.refetch} />;
  if (!snapshot || !prediction) {
    return (
      <div className="forecast-panel forecast-empty">
        <TrendingUp size={23} aria-hidden="true" />
        <strong>这个交易日没有可展示的预测。</strong>
        <p>在时间轴上选择其他交易日。</p>
      </div>
    );
  }

  const horizon = snapshot.horizon ? boundedHorizon(snapshot.horizon) : fallbackHorizon;
  const outcome = revealed && outcomeQuery.data?.as_of === asOf ? outcomeQuery.data : undefined;
  const sameBasis = snapshot.basis === 'as_of_close';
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
      <div className="forecast-workspace">
          <section className="forecast-panel forecast-market" aria-labelledby="forecast-chart-title">
            <div className="forecast-panel-head">
              <div className="forecast-security">
                <h2 id="forecast-chart-title">{prediction.name}</h2>
                <p className="forecast-ticker">{prediction.symbol}</p>
              </div>
              <div className="forecast-market-stats" aria-live="polite">
                {!sameBasis ? <span>模型得分 <strong>{finiteText(prediction.score, 3)}</strong></span> : null}
                {actualCompatible && typeof finalActual === 'number' && Number.isFinite(finalActual) ? (
                  <span className="forecast-result">第 {horizon} 日实际 <strong>{formatForecastPercent(finalActual)}</strong></span>
                ) : null}
              </div>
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
              </button> : <span><Clock3 size={15} aria-hidden="true" />等待五个交易日后结算</span>}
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
              <a className="forecast-evidence-jump" href="#forecast-graph-title">查看同行与财报 <ChevronRight size={14} aria-hidden="true" /></a>
            </div>
          </section>
        <Ranking predictions={predictions} selected={prediction.symbol} horizon={horizon} comparable={sameBasis} actuals={actuals} onSelect={onSelect} />
      </div>
      {focusedSymbol && graphQuery.isError
        ? <ErrorState title="无法读取公司业务关系" error={graphQuery.error} onRetry={graphQuery.refetch} />
        : focusedSymbol && graphQuery.isLoading
          ? <div className="forecast-panel forecast-empty" role="status"><Loader2 size={20} className="spin" aria-hidden="true" />正在读取业务图谱…</div>
          : <ForecastEvidence key={prediction.symbol} graph={focusedSymbol ? graphQuery.data ?? undefined : snapshot.graph} prediction={prediction} asOf={asOf} />}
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
        {calendar?.market_as_of ? <small>行情截至 {formatDate(calendar.market_as_of)}</small> : null}
      </header>
      {calendarQuery.isLoading ? <LoadingState /> : null}
      {calendarQuery.isError ? <ErrorState title="无法读取交易日" error={calendarQuery.error} onRetry={calendarQuery.refetch} /> : null}
      {calendar && latest && selected ? (
        <>
          {requestedDay && requestedDay !== selected ? (
            <p className="forecast-date-notice" role="status">{requestedDay} 暂无预测，已切换到最近可用交易日。</p>
          ) : null}
          <div className="forecast-session-shell">
            <TradingDayControl dates={dates} selected={selected} latest={latest} onSelect={selectDay} />
            {renderDay === selected ? <ForecastSession key={selected} asOf={selected} fallbackHorizon={horizon} /> : <LoadingState />}
          </div>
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
