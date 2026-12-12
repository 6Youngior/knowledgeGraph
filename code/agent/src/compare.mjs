// Join on exact research day and ticker. Never consult the settlement endpoint.
function pct(value) {
  return Number.isFinite(value) ? (value >= 0 ? "+" : "") + value.toFixed(2) + "%" : "—";
}

export async function comparePeers(base, date, business, symbols) {
  const query = new URLSearchParams({ as_of: date, business });
  if (symbols) query.set("symbols", symbols);

  async function read(path) {
    const response = await fetch(base + path, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(typeof error?.detail === "string" ? error.detail : "无法读取同日的图谱和预测。");
    }
    const result = await response.json();
    if (result.as_of !== date) throw new Error("返回的研究日不一致，已取消比较。");
    return result;
  }

  const [peers, forecast] = await Promise.all([
    read("/api/stocks/peers?" + query), read("/api/forecast/" + date),
  ]);
  if (forecast.horizon !== 5 || peers.end_date !== date) {
    throw new Error("行情日期或预测窗口不一致，已取消比较。");
  }
  const requested = symbols ? new Set(symbols.split(",")) : null;
  const forecasts = new Map(forecast.predictions.map(p => [p.symbol, p]));
  const eligible = [], missing = [];
  for (const row of peers.ranked) {
    if (requested && !requested.has(row.symbol)) continue;
    const source = row.evidence;
    if (!source?.available_at || source.available_at > date || !source.page) {
      throw new Error("财报页码或可用日期不符合研究时点，已取消比较。");
    }
    const p = forecasts.get(row.symbol);
    if (!Number.isFinite(p?.forecast_pct?.[4])) {
      missing.push(row.symbol);
      continue;
    }
    eligible.push({ ...row, estimate: p.forecast_pct[4], baseline: p.price_volume_forecast_pct?.[4] });
  }
  const notes = [];
  if (peers.without_evidence?.length) notes.push("暂无该业务证据：" + peers.without_evidence.join("、"));
  if (missing.length) notes.push("缺少第五日预测：" + missing.join("、"));
  if (eligible.length < 2) throw new Error(["同日有证据且有预测的公司不足两家。", ...notes].join(" "));
  eligible.sort((a, b) => b.estimate - a.estimate || a.symbol.localeCompare(b.symbol));
  const lines = [
    date + " · " + peers.business + " · " + eligible.length + "/" + peers.candidate_count + " 家可比较",
    "按未来五日预测排序；过去五日仅作参考。差值为预测减量价基线，非实际收益。",
    "", "| 公司 | 过去五日 | 未来五日预测 | 量价基线 | 差值（百分点） | 财报依据 |",
    "| --- | ---: | ---: | ---: | ---: | --- |",
  ];
  for (const row of eligible) {
    const e = row.evidence;
    const delta = Number.isFinite(row.baseline) ? (row.estimate - row.baseline).toFixed(2) : "—";
    const link = "[" + e.title + " · 第 " + e.page + " 页](" + e.url + ")";
    lines.push("| " + [row.name + " (" + row.symbol + ")", pct(row.five_day_change_pct),
      pct(row.estimate), pct(row.baseline), delta, link].join(" | ") + " |");
  }
  lines.push("", ...notes, "输入 `/web` 查看这组公司的预测曲线。");
  return { content: lines.join("\n"), symbols: eligible.map(row => row.symbol) };
}
