import { useMemo } from 'react';
import type { EChartsOption, LineSeriesOption } from 'echarts';
import { LineChart } from 'lucide-react';
import type { ForecastHistory, ForecastPrediction } from '../types';
import { EChart } from './EChart';

const FORECAST = '#e8c975';
const HISTORY = '#dae3d3';
const ACTUAL = '#8bddac';
const BASELINE = '#b8acd9';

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
      lineStyle: { width: 2.15, color: HISTORY },
      itemStyle: { color: HISTORY },
      areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
        colorStops: [{ offset: 0, color: '#a9c2a836' }, { offset: 1, color: '#a9c2a803' }] }, origin: 'start' },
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
      symbolSize: 4,
      connectNulls: false,
      lineStyle: { width: 2.6, type: [6, 5], color: FORECAST },
      itemStyle: { color: FORECAST },
      markPoint: typeof finalForecast === 'number' ? {
        silent: true,
        symbol: 'circle',
        symbolSize: 9,
        itemStyle: { color: FORECAST, borderColor: '#746846', borderWidth: 1.3 },
        label: { show: false },
        data: [{ name: '五日预测', coord: [labels[labels.length - 1], finalForecast] }],
      } : undefined,
    });
  }
  if (hasActual) {
    series.push({
      name: '实际走势',
      type: 'line',
      data: [...padding, 0, ...actual],
      symbol: 'circle',
      symbolSize: 5,
      connectNulls: false,
      lineStyle: { width: 2.5, color: ACTUAL },
      itemStyle: { color: ACTUAL },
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
      lineStyle: { width: 1.8, type: 'dotted', color: BASELINE },
      itemStyle: { color: BASELINE },
    });
  }
  if (hasFuture && series.length) {
    series[0].markLine = {
      silent: true,
      animation: false,
      symbol: 'none',
      label: { show: true, position: 'end', rotate: 0, distance: 7, color: '#e0ce9b', fontSize: 11.5,
        formatter: () => asOf.slice(5).replace('-', '/') + ' 收盘' },
      lineStyle: { color: '#8c805b', type: 'solid' },
      data: [{ xAxis: asOf }, { yAxis: 0, label: { show: false }, lineStyle: { color: '#637268', type: 'solid' } }],
    };
    series[0].markArea = {
      silent: true,
      itemStyle: { color: '#e5c27514' },
      data: [[{ xAxis: asOf }, { xAxis: labels.at(-1) }]],
    };
  }

  const option: EChartsOption = {
    animation: false,
    textStyle: { fontFamily: 'Segoe UI, Microsoft YaHei, sans-serif' },
    grid: { left: 45, right: 26, top: 32, bottom: 29 },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      confine: true,
      backgroundColor: '#263b32',
      borderColor: '#5f7464',
      textStyle: { color: '#f2f1e8', fontSize: 13 },
      axisPointer: { lineStyle: { color: '#a5b6a4' } },
      valueFormatter: (value) => typeof value === 'number'
        ? usePrice ? value.toFixed(2) : formatForecastPercent(value)
        : '—',
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: labels,
      axisLine: { lineStyle: { color: '#536457' } },
      axisTick: { show: false },
      axisLabel: {
        color: '#b9c6b8',
        fontSize: 12,
        hideOverlap: true,
        formatter: (value: string) => value.length === 10 && value[4] === '-' ? value.slice(5).replace('-', '/') : value,
      },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: { color: '#b9c6b8', fontSize: 12, formatter: usePrice ? '{value}' : '{value}%' },
      splitLine: { lineStyle: { color: '#30473c' } },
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
        <span>{chart.usePrice ? '收盘价' : '以回放日收盘价为起点'}</span>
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
