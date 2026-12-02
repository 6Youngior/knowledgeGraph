import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowUpRight, ChevronDown, FileText, ListFilter } from 'lucide-react';
import { api, errorMessage } from '../api';
import { ReplayTimeline } from '../components/ReplayTimeline';
import type { PeerCompany, PeerOptions, PeerSnapshot } from '../types';
import '../styles/peer-replay.css';

const EXAMPLE_BUSINESS = 'ai-chip';
const EXAMPLE_DATES = ['2025-09-30', '2026-10-30'];
const EXAMPLE_SYMBOLS = ['688041.SH', '688256.SH', '603893.SH', '688608.SH', '688008.SH'];
const EXAMPLE_FOCUS = '603893.SH';

function tradingRequest(options: PeerOptions) {
  const params = new URLSearchParams(window.location.search);
  const business = params.get('business');
  const match = options.categories.find((item) => item.id === business || item.label === business);
  const category = match?.id ?? options.categories.find((item) => item.id === EXAMPLE_BUSINESS)?.id ?? options.categories[0].id;
  const preferred = business ? params.get('date') ?? '' : EXAMPLE_DATES[1];
  const timestamp = new Date(preferred + 'T00:00:00Z');
  const latest = options.dates[options.dates.length - 1];
  const date = Number.isFinite(timestamp.getTime()) && timestamp.toISOString().slice(0, 10) === preferred
    && preferred >= options.dates[0] && preferred <= latest ? preferred : latest;
  const known = new Set(options.companies.map((company) => company.symbol));
  const requested = business ? params.get('symbols')?.toUpperCase().split(',').map((symbol) => symbol.trim()) : EXAMPLE_SYMBOLS;
  const valid = requested ? [...new Set(requested.filter((symbol) => known.has(symbol)))] : [];
  const notice = business && (!match || requested?.some((symbol) => !known.has(symbol)) || (preferred && preferred !== date))
    ? '链接中的部分条件超出本地研究范围，请核对当前日期、业务和候选。' : '';
  return { date, category, symbols: valid.length ? valid : null, notice };
}

function CandidatePicker({ companies, symbols, onApply }: {
  companies: PeerCompany[];
  symbols: string[] | null;
  onApply: (symbols: string[] | null) => void;
}) {
  const details = useRef<HTMLDetailsElement>(null);
  const [draft, setDraft] = useState<string[]>(symbols ?? companies.map((company) => company.symbol));
  const apply = (selection: string[] | null) => {
    onApply(selection);
    if (details.current) details.current.open = false;
  };
  return (
    <details ref={details} className="peer-candidates">
      <summary onClick={() => {
        if (!details.current?.open) setDraft(symbols ?? companies.map((company) => company.symbol));
      }}>
        <ListFilter size={15} aria-hidden="true" />{symbols?.length ?? companies.length} 家候选<ChevronDown size={14} aria-hidden="true" />
      </summary>
      <div className="peer-candidate-popover">
        <h2>选择候选公司</h2>
        <div className="peer-candidate-list">
          {companies.map((company) => (
            <label key={company.symbol}>
              <input type="checkbox" checked={draft.includes(company.symbol)} onChange={(event) => {
                const include = event.currentTarget.checked;
                setDraft((current) => include ? [...current, company.symbol] : current.filter((symbol) => symbol !== company.symbol));
              }} />
              <span>{company.name}</span><small>{company.symbol}</small>
            </label>
          ))}
        </div>
        <div className="peer-candidate-actions">
          <button type="button" className="forecast-secondary" onClick={() => apply(null)}>使用全部</button>
          <button type="button" className="forecast-primary" disabled={!draft.length} onClick={() => apply(draft)}>应用选择</button>
        </div>
      </div>
    </details>
  );
}

const formatStatementAmount = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function PeerFinancials({ date, symbol }: { date: string; symbol: string }) {
  const query = useQuery({
    queryKey: ['filing-financials', date, symbol], queryFn: () => api.filingFinancials(date, symbol), staleTime: 60_000, retry: 1,
  });
  if (query.isError) return <p className="peer-source-empty" role="alert">{errorMessage(query.error)}</p>;
  if (!query.data) return <p className="peer-source-empty" role="status">正在读取合并报表…</p>;
  const report = query.data.reports[0];
  if (!report) return <p className="peer-source-empty">截至 {date} 暂无已归档的合并报表。</p>;
  const title = `${report.period_end.slice(0, 4)} ${report.period_type === 'half_year' ? '年中报' : '年报'}`;
  return (
    <div className="peer-financials">
      <p className="peer-source-date">{title} · 披露于 <time dateTime={report.available_at}>{report.available_at}</time></p>
      <table aria-label={`${title}合并报表`}>
        <thead><tr><th scope="col">指标</th><th scope="col">亿元</th><th scope="col">原表</th></tr></thead>
        <tbody>{report.values.map((metric) => (
          <tr key={metric.metric}>
            <th scope="row">{metric.label}</th>
            <td>{formatStatementAmount.format(Number(metric.amount_cny) / 1e8)}</td>
            <td><a href={metric.url} target="_blank" rel="noreferrer" aria-label={`${metric.label}第 ${metric.page} 页`}>{metric.page} 页</a></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function PeerResults({ snapshot, companies, selectedSymbol, financials, onEvidenceView, onSelect }: {
  snapshot: PeerSnapshot;
  companies: Map<string, PeerCompany>;
  selectedSymbol: string;
  financials: boolean;
  onEvidenceView: (financials: boolean) => void;
  onSelect: (symbol: string) => void;
}) {
  const { ranked, without_evidence: missing } = snapshot;
  const selected = ranked.find((row) => row.symbol === selectedSymbol);
  const selectedCompany = selected ?? (missing.includes(selectedSymbol) ? companies.get(selectedSymbol) : undefined)
    ?? ranked[0] ?? companies.get(missing[0]);
  const focus = ranked.find((row) => row.symbol === selectedCompany?.symbol);
  const limit = Math.max(1, ...ranked.map((row) => Math.abs(row.five_day_change_pct ?? 0)));

  return (
    <div className="peer-workspace">
      <section className="peer-ranking" aria-labelledby="peer-ranking-title">
        <header className="peer-ranking-head">
          <div>
            <h2 id="peer-ranking-title">{snapshot.business}</h2>
            <p>收盘价区间 <time dateTime={snapshot.start_date}>{snapshot.start_date}</time> 至 <time dateTime={snapshot.end_date}>{snapshot.end_date}</time></p>
          </div>
          <div className="peer-tally"><strong>{ranked.length}<span> / {snapshot.candidate_count}</span></strong><span>有图谱证据</span></div>
        </header>
        <div className="peer-column-head"><span>公司</span><span>过去五日涨跌</span></div>
        {ranked.length ? <ol className="peer-rank-list">
          {ranked.map((row, index) => {
            const change = row.five_day_change_pct;
            const magnitude = Math.abs(change ?? 0) / limit * 50;
            return (
              <li key={row.symbol}>
                <button type="button" className="peer-row" aria-pressed={selectedCompany?.symbol === row.symbol}
                  onClick={() => onSelect(row.symbol)}>
                  <span className="peer-rank-number">{String(index + 1).padStart(2, '0')}</span>
                  <span className="peer-company"><strong>{row.name}</strong><small>{row.symbol}</small></span>
                  <span className="peer-magnitude" aria-hidden="true">
                    <i className={(change ?? 0) >= 0 ? 'up' : 'down'} style={{ '--magnitude': magnitude + '%' } as CSSProperties} />
                  </span>
                  <strong className="peer-return">{change === null ? '—' : (change >= 0 ? '+' : '') + change.toFixed(2) + '%'}</strong>
                </button>
              </li>
            );
          })}
        </ol> : <p className="peer-empty-ranking">这个日期暂未找到符合条件的业务证据。</p>}
        {missing.length ? <div className="peer-unconfirmed">
          <h3>该日期暂无证据</h3>
          <div>{missing.map((symbol) => <button type="button" key={symbol} aria-pressed={selectedCompany?.symbol === symbol}
            onClick={() => onSelect(symbol)}>{companies.get(symbol)?.name ?? symbol}</button>)}</div>
        </div> : null}
      </section>
      <aside className="peer-source" aria-labelledby="peer-source-title" aria-live="polite">
        <header>
          <FileText size={17} aria-hidden="true" /><h2 id="peer-source-title">财报证据</h2>
          <div className="peer-evidence-switch" role="group" aria-label="财报视图">
            <button type="button" aria-pressed={!financials} onClick={() => onEvidenceView(false)}>业务</button>
            <button type="button" aria-pressed={financials} onClick={() => onEvidenceView(true)}>财务</button>
          </div>
        </header>
        {selectedCompany ? <div className="peer-source-company"><h3>{selectedCompany.name}</h3><span>{selectedCompany.symbol}</span></div> : null}
        {financials && selectedCompany ? <PeerFinancials date={snapshot.as_of} symbol={selectedCompany.symbol} /> : focus ? (
          <>
            <p className="peer-source-date">披露于 <time dateTime={focus.evidence.available_at}>{focus.evidence.available_at}</time></p>
            <blockquote>{focus.evidence.quote.replace(/\s+/g, ' ')}</blockquote>
            <a className="peer-source-file" href={focus.evidence.url} target="_blank" rel="noreferrer">
              <span>{focus.evidence.title}<small>第 {focus.evidence.page} 页</small></span>
              <ArrowUpRight size={18} aria-hidden="true" />
            </a>
          </>
        ) : <p className="peer-source-empty">截至 {snapshot.as_of}，图谱在最近 {snapshot.evidence_days} 天的财报中暂无该公司的相关业务证据。</p>}
      </aside>
    </div>
  );
}

function PeerWorkspace({ options }: { options: PeerOptions }) {
  const [selection, setSelection] = useState(() => tradingRequest(options));
  const [selectedSymbol, setSelectedSymbol] = useState(() => new URLSearchParams(window.location.search).get('symbol') ?? EXAMPLE_FOCUS);
  const [financials, setFinancials] = useState(false);
  const { date, category, symbols } = selection;
  const companies = useMemo(() => new Map(options.companies.map((company) => [company.symbol, company])), [options.companies]);
  const dates = useMemo(() => options.dates.includes(date) ? options.dates : [...options.dates, date].sort(), [options.dates, date]);
  const latest = options.dates[options.dates.length - 1];
  const snapshot = useQuery({
    queryKey: ['historical-peers', date, category, symbols],
    queryFn: () => api.historicalPeers(date, category, symbols), staleTime: 60_000, retry: 1,
  });
  const example = category === EXAMPLE_BUSINESS && symbols?.length === EXAMPLE_SYMBOLS.length
    && EXAMPLE_SYMBOLS.every((symbol) => symbols.includes(symbol));
  useEffect(() => {
    const url = new URL(window.location.href);
    url.searchParams.set('date', date);
    url.searchParams.set('business', category);
    if (symbols) url.searchParams.set('symbols', symbols.join(','));
    else url.searchParams.delete('symbols');
    if (selectedSymbol) url.searchParams.set('symbol', selectedSymbol);
    window.history.replaceState({}, '', url.pathname + url.search + url.hash);
  }, [date, category, symbols, selectedSymbol]);
  const selectDate = (next: string) => setSelection((current) => ({ ...current, date: next, notice: '' }));

  return (
    <div className="forecast-page peer-page">
      <header className="forecast-caption"><h1>历史同业</h1><p>行情截至 <time dateTime={latest}>{latest}</time></p></header>
      <div className="peer-controls">
        <label className="peer-business-select">细分业务
          <select aria-label="细分业务" value={category} onChange={(event) => {
            const next = event.target.value;
            setSelection((current) => ({ ...current, category: next, notice: '' }));
          }}>
            {options.categories.map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
          </select>
        </label>
        <CandidatePicker companies={options.companies} symbols={symbols}
          onApply={(next) => setSelection((current) => ({ ...current, symbols: next, notice: '' }))} />
        {example ? <div className="peer-example-dates" aria-label="案例日期">
          {EXAMPLE_DATES.filter((day) => options.dates.includes(day)).map((day) =>
            <button key={day} className="forecast-secondary" type="button" aria-pressed={date === day} onClick={() => selectDate(day)}>{day}</button>)}
        </div> : null}
      </div>
      {selection.notice ? <p className="forecast-date-notice" role="status">{selection.notice}</p> : null}
      <ReplayTimeline dates={dates} selected={date} latest={latest} onSelect={selectDate} exampleDay={null} />
      {snapshot.data ? <PeerResults snapshot={snapshot.data} companies={companies} selectedSymbol={selectedSymbol}
        financials={financials} onEvidenceView={setFinancials} onSelect={setSelectedSymbol} /> : <div className="peer-message" role={snapshot.isError ? 'alert' : 'status'}>
        {snapshot.isError ? <>{errorMessage(snapshot.error)} <button type="button" className="forecast-secondary"
          onClick={() => snapshot.refetch()}>重试</button></> : '正在读取该日期的财报和行情…'}
      </div>}
    </div>
  );
}

export default function PeerReplay() {
  const options = useQuery({ queryKey: ['historical-peer-options'], queryFn: api.peerOptions, staleTime: 60_000, retry: 1 });
  if (!options.data?.dates.length || !options.data.categories.length) return (
    <div className="forecast-page peer-page">
      <header className="forecast-caption"><h1>历史同业</h1></header>
      <div className="peer-message" role={options.isError ? 'alert' : 'status'}>
        {options.isError ? <>{errorMessage(options.error)} <button className="forecast-secondary" type="button"
          onClick={() => options.refetch()}>重试</button></> : options.isPending ? '正在读取历史研究范围…' : '暂时没有可用的历史行情。'}
      </div>
    </div>
  );
  return <PeerWorkspace options={options.data} />;
}
