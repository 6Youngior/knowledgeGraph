import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { ArrowLeft, ArrowRight, CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react';

const EXAMPLE_DAY = '2026-01-06';

function shortDay(date: string) {
  return date.slice(5).replace('-', '/');
}

function dateTicks(dates: string[]) {
  const last = dates.length - 1;
  const firstYear = Number(dates[0].slice(0, 4));
  const lastYear = Number(dates[last].slice(0, 4));
  const longRange = lastYear - firstYear > 1;
  const mids = dates.flatMap((date, index) => {
    const month = Number(date.slice(5, 7));
    const position = 100 * index / last;
    if (index === 0 || position <= 12 || position >= 88) return [];
    if (longRange) {
      const year = Number(date.slice(0, 4));
      return year !== lastYear && date.slice(0, 4) !== dates[index - 1].slice(0, 4)
        ? [{ label: String(year), position }] : [];
    }
    return month % 3 === 1 && date.slice(0, 7) !== dates[index - 1].slice(0, 7)
      ? [{ label: `${month} 月`, position }] : [];
  });
  return last > 0
    ? [{ label: longRange ? String(firstYear) : shortDay(dates[0]), position: 0 }, ...mids,
      { label: longRange ? String(lastYear) : shortDay(dates[last]), position: 100 }]
    : [{ label: shortDay(dates[0]), position: 0 }];
}

export function ReplayTimeline({ dates, selected, latest, onSelect, exampleDay = EXAMPLE_DAY }: {
  dates: string[];
  selected: string;
  latest: string;
  onSelect: (date: string) => void;
  exampleDay?: string | null;
}) {
  const index = dates.indexOf(selected);
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState(selected.slice(0, 7));
  const calendar = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const datesWithForecasts = useMemo(() => new Set(dates), [dates]);
  const ticks = useMemo(() => dateTicks(dates), [dates]);
  const [year, monthNumber] = month.split('-').map(Number);
  const days = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  const gaps = (new Date(`${month}-01T00:00:00Z`).getUTCDay() + 6) % 7;

  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !calendar.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener('pointerdown', closeOutside);
    return () => document.removeEventListener('pointerdown', closeOutside);
  }, [open]);

  function shiftMonth(amount: number) {
    setMonth(new Date(Date.UTC(year, monthNumber - 1 + amount, 1)).toISOString().slice(0, 7));
  }

  function chooseDate(date: string) {
    onSelect(date);
    setOpen(false);
    trigger.current?.focus();
  }

  const replayDay = exampleDay && datesWithForecasts.has(exampleDay) ? exampleDay : null;

  return (
    <section className="forecast-replay-bar" aria-label="历史回放">
      <div className="forecast-replay-date">
        <span className="forecast-replay-label">回放日期</span>
        <div className="forecast-calendar" ref={calendar} onKeyDown={(event) => {
          if (open && event.key === 'Escape') {
            event.preventDefault();
            setOpen(false);
            trigger.current?.focus();
          }
        }}>
          <button ref={trigger} className="forecast-date-trigger" type="button" aria-expanded={open}
            aria-controls="forecast-calendar-panel" aria-label={`打开交易日日历，当前 ${selected}`}
            onClick={() => { setMonth(selected.slice(0, 7)); setOpen((value) => !value); }}>
            <CalendarDays size={15} aria-hidden="true" />
            <time dateTime={selected}>{selected}</time>
            <ChevronDown size={13} aria-hidden="true" />
          </button>
          {open ? (
            <div className="forecast-calendar-panel" id="forecast-calendar-panel">
              <div className="forecast-month-head">
                <button className="forecast-icon" type="button" aria-label="上个月" disabled={month <= dates[0].slice(0, 7)}
                  onClick={() => shiftMonth(-1)}><ChevronLeft size={16} aria-hidden="true" /></button>
                <strong aria-live="polite">{year} 年 {monthNumber} 月</strong>
                <button className="forecast-icon" type="button" aria-label="下个月" disabled={month >= latest.slice(0, 7)}
                  onClick={() => shiftMonth(1)}><ChevronRight size={16} aria-hidden="true" /></button>
              </div>
              <div className="forecast-month-grid">
                {[...'一二三四五六日'].map((day) => <span className="forecast-weekday" key={day}>{day}</span>)}
                {Array.from({ length: gaps }, (_, gap) => <span aria-hidden="true" key={`gap-${gap}`} />)}
                {Array.from({ length: days }, (_, i) => {
                  const date = `${month}-${String(i + 1).padStart(2, '0')}`;
                  return <button type="button" key={date} aria-label={date} aria-current={date === selected ? 'date' : undefined}
                    disabled={!datesWithForecasts.has(date)} onClick={() => chooseDate(date)}>{i + 1}</button>;
                })}
              </div>
              <select aria-label="选择历史交易日" value={selected} onChange={(event) => chooseDate(event.target.value)}>
                {dates.map((date) => <option key={date} value={date}>{date}</option>)}
              </select>
            </div>
          ) : null}
        </div>
        <div className="forecast-date-steps">
          <button className="forecast-icon" type="button" disabled={index < 1} onClick={() => onSelect(dates[index - 1])}
            aria-label="上一个交易日"><ArrowLeft size={15} aria-hidden="true" /></button>
          <button className="forecast-icon" type="button" disabled={index >= dates.length - 1} onClick={() => onSelect(dates[index + 1])}
            aria-label="下一个交易日"><ArrowRight size={15} aria-hidden="true" /></button>
        </div>
      </div>
      <div className="forecast-timeline" style={{ '--progress': `${100 * index / Math.max(dates.length - 1, 1)}%` } as CSSProperties}>
        <input id="forecast-date-range" type="range" aria-label="交易日时间轴" aria-valuetext={selected}
          min={0} max={dates.length - 1} step={1} value={index} disabled={dates.length === 1}
          onChange={(event) => onSelect(dates[Number(event.target.value)])} />
        <div className="forecast-timeline-days" aria-hidden="true">
          {ticks.map(({ label, position }) => <span className={position === 0 || position === 100 ? 'endpoint' : ''}
            key={position} style={{ left: `${position}%` }}>{label}</span>)}
        </div>
      </div>
      {selected !== latest || replayDay ? (
        <button className="forecast-latest" type="button" onClick={() => onSelect(selected === latest && replayDay ? replayDay : latest)}>
          {selected === latest ? '试一次回放' : '回到最新'}<ArrowRight size={14} aria-hidden="true" />
        </button>
      ) : null}
    </section>
  );
}
