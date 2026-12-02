import { useMemo } from 'react';
import type { EChartsOption, LineSeriesOption } from 'echarts';
import { LineChart } from 'lucide-react';
import type { ForecastHistory, ForecastPrediction } from '../types';
import { EChart } from './EChart';

const GOLD = '#aa500f';
const BLUE = '#1d50cc';
const TEAL = '#137259';
const VIOLET = '#72638f';

export function formatForecastPercent(value: number | null | undefined): string {
  return typeof value === 'number' && Number.isFinite(value)
    ? (value > 0 ? '+' : '') + value.toFixed(2) + '%'
    : '—';
}

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function buildChart({
  asOf, horizon, history, prediction, forecastDates, actualDates, actualPct, comparable, showBaseline,
}: {
  asOf: string;
  horizon: number;
  history?: ForecastHistory;
  prediction: ForecastPrediction;
  forecastDates?: string[];
  actualDates?: string[];
  actualPct?: (number | null)[];
  comparable: boolean;
  showBaseline?: boolean;
}) {
  const pointsByDay = new Map<string, number>();
  history?.dates.forEach((date, index) => {
    const close = finiteNumber(history.close[index]);
    if (date <= asOf && close !== null && close > 0) pointsByDay.set(date, close);
  });
  const points = [...pointsByDay].sort(([a], [b]) => a.localeCompare(b)).slice(-12);
  const base = pointsByDay.get(asOf);
  const forecast = Array.from({ length: horizon }, (_, index) => (
    comparable ? finiteNumber(prediction.forecast_pct?.[index]) : null
  ));
  const actual = Array.from({ length: horizon }, (_, index) => (
    comparable ? finiteNumber(actualPct?.[index]) : null
  ));
  const baseline = Array.from({ length: horizon }, (_, index) => (
    comparable && showBaseline ? finiteNumber(prediction.price_volume_forecast_pct?.[index]) : null
  ));
  const hasForecast = forecast.some((value) => value !== null);
  const hasActual = actual.some((value) => value !== null);
  const hasBaseline = baseline.some((value) => value !== null);
  const hasFuture = hasForecast || hasActual || hasBaseline;
  const hasPast = points.length > 0;
  const usePrice = !base && !hasFuture;
  const showPast = hasPast && (base !== undefined || usePrice);
  const priorDates = showPast ? points.map(([date]) => date) : [];
  if (hasFuture && priorDates.at(-1) !== asOf) priorDates.push(asOf);
  const labels = [...priorDates];
  if (hasFuture) {
    for (let index = 0; index < horizon; index += 1) {
      labels.push(actualDates?.[index] ?? forecastDates?.[index] ?? '第 ' + (index + 1) + ' 日');
    }
  }

  const series: LineSeriesOption[] = [];
  if (showPast) {
    const data = points.map(([, close]) => usePrice ? close : (close / (base as number) - 1) * 100);
    series.push({
      name: usePrice ? '历史收盘价' : '历史走势',
      type: 'line',
      data,
      showSymbol: points.length < 3,
      lineStyle: { width: 2.4, color: BLUE },
      itemStyle: { color: BLUE },
      areaStyle: { color: BLUE, opacity: .10, origin: 'start' },
    });
  }
  const padding = Array<number | null>(Math.max(0, priorDates.length - 1)).fill(null);
  const finalForecast = forecast[horizon - 1];
  if (hasForecast) {
    series.push({
      name: '模型预测',
      type: 'line',
      data: [...padding, 0, ...forecast],
      symbol: 'circle',
      symbolSize: 5,
      connectNulls: false,
      lineStyle: { width: 2.5, type: 'dashed', color: GOLD },
      itemStyle: { color: GOLD },
      markPoint: typeof finalForecast === 'number' ? {
        silent: true,
        symbol: 'circle',
        symbolSize: 5,
        label: {
          show: true, position: 'left', distance: 5,
          color: '#7a3d10', fontSize: 13, fontWeight: 700,
          backgroundColor: '#fff6e6', padding: [4, 6], borderColor: '#ca9a64', borderWidth: 1,
          formatter: () => formatForecastPercent(finalForecast),
        },
        data: [{ name: '五日预测', coord: [labels[labels.length - 1], finalForecast] }],
      } : undefined,
    });
  }
  if (hasActual) {
    series.push({
      name: '揭晓走势',
      type: 'line',
      data: [...padding, 0, ...actual],
      symbol: 'circle',
      symbolSize: 5,
      connectNulls: false,
      lineStyle: { width: 2.5, color: TEAL },
      itemStyle: { color: TEAL },
    });
  }
  if (hasBaseline) {
    series.push({
      name: '量价基线',
      type: 'line',
      data: [...padding, 0, ...baseline],
      symbol: 'diamond',
      symbolSize: 4,
      connectNulls: false,
      lineStyle: { width: 1.8, type: 'dotted', color: VIOLET },
      itemStyle: { color: VIOLET },
    });
  }
  if (hasFuture && series.length) {
    series[0].markLine = {
      silent: true,
      animation: false,
      symbol: 'none',
      label: { show: true, position: 'end', rotate: 0, distance: 3, color: '#7d481e', fontSize: 12,
        backgroundColor: '#fff6e6', borderColor: '#ca9a64', borderWidth: 1, padding: [3, 5],
        formatter: () => asOf.slice(5).replace('-', '/') + ' 收盘' },
      lineStyle: { color: '#bf915e', type: 'solid' },
      data: [{ xAxis: asOf }],
    };
    series[0].markArea = {
      silent: true,
      itemStyle: { color: 'rgba(215,163,83,.14)' },
      data: [[{ xAxis: asOf }, { xAxis: labels.at(-1) }]],
    };
  }

  const option: EChartsOption = {
    animation: false,
    textStyle: { fontFamily: 'Inter, Microsoft YaHei, sans-serif' },
    grid: { left: 47, right: 22, top: 31, bottom: 30 },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      confine: true,
      backgroundColor: '#1b2d47',
      borderColor: '#364b65',
      textStyle: { color: '#f4f7fc' },
      valueFormatter: (value) => typeof value === 'number'
        ? usePrice ? value.toFixed(2) : formatForecastPercent(value)
        : '—',
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: labels,
      axisLine: { lineStyle: { color: '#bfc8d4' } },
      axisTick: { show: false },
      splitLine: { show: true, lineStyle: { color: '#e3eaf4' } },
      axisLabel: {
        color: '#536276',
        fontSize: 12,
        hideOverlap: true,
        formatter: (value: string) => value.length === 10 && value[4] === '-' ? value.slice(5).replace('-', '/') : value,
      },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: { color: '#536276', fontSize: 12, formatter: usePrice ? '{value}' : '{value}%' },
      splitLine: { lineStyle: { color: '#d5dde7' } },
    },
    series,
  };
  return {
    option, showPast, hasForecast, hasActual, hasBaseline, usePrice,
    seriesCount: series.length, finalActual: actual[horizon - 1],
  };
}

export function ForecastChart({
  asOf, horizon, history, prediction, forecastDates, actualDates, actualPct, comparable, showBaseline,
}: Parameters<typeof buildChart>[0]) {
  const chart = useMemo(
    () => buildChart({ asOf, horizon, history, prediction, forecastDates, actualDates, actualPct, comparable, showBaseline }),
    [asOf, horizon, history, prediction, forecastDates, actualDates, actualPct, comparable, showBaseline],
  );
  if (!chart.seriesCount) {
    return (
      <div className="forecast-empty forecast-chart-empty">
        <LineChart size={20} aria-hidden="true" />
        <p>这个交易日暂无可绘制的行情或逐日预测。</p>
      </div>
    );
  }
  return (
    <>
      <div className="forecast-chart-keys">
        <span>{chart.usePrice ? '收盘价' : '相对预测日收盘价的累计涨跌'}</span>
        <div aria-label="曲线图例">
          {chart.showPast ? <span><i className="history" />历史</span> : null}
          {chart.hasForecast ? <span><i className="estimate" />预测</span> : null}
          {chart.hasActual ? <span><i className="actual" />实际</span> : null}
          {chart.hasBaseline ? <span><i className="baseline" />量价基线</span> : null}
        </div>
      </div>
      <div role="img" aria-label={prediction.name + '的股票走势图' + (chart.hasActual ? '，第 ' + horizon + ' 日实际涨跌 ' + formatForecastPercent(chart.finalActual) : '')}>
        <EChart
          key={prediction.symbol + ':' + [chart.showPast, chart.hasForecast, chart.hasActual, chart.hasBaseline, chart.usePrice].join(':')}
          className="forecast-chart"
          option={chart.option}
        />
      </div>
    </>
  );
}
