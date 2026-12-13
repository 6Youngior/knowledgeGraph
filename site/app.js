(() => {
  "use strict";

  const CASES = {
    "2026-10-12": {
      label: "2026-10-12 · AI 加速芯片", note: "AI 加速芯片 · 寒武纪 vs 海光信息",
      product: "AI 加速芯片", keyword: "芯片", target: "ai-chip",
      symbols: ["688256.SH", "688041.SH"],
    },
    "2026-10-26": {
      label: "2026-10-26 · AI 服务器", note: "AI 服务器 · 浪潮信息 vs 中科曙光",
      product: "AI 服务器", keyword: "服务器", target: "ai-server",
      symbols: ["000977.SZ", "603019.SH"],
    },
    "2026-11-02": {
      label: "2026-11-02 · 大模型", note: "大模型及服务 · 科大讯飞 vs 昆仑万维",
      product: "大模型及服务", keyword: "大模型", target: "llm",
      symbols: ["002230.SZ", "300418.SZ"],
    },
    "2026-10-19": {
      label: "2026-10-19 · 液冷",
      note: "液冷设备与系统 · 高澜股份 vs 中科曙光",
      product: "液冷设备与系统",
      keyword: "液冷", target: "liquid-cooling",
      symbols: ["300499.SZ", "603019.SH"],
    },
    "2026-08-24": {
      label: "2026-08-24 · 光模块",
      note: "光模块 · 天孚通信 vs 新易盛",
      product: "光模块",
      keyword: "光模块", target: "transceiver",
      symbols: ["300394.SZ", "300502.SZ"],
    },
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  const state = {
    caseKey: "2026-10-12",
    selected: "688256.SH",
    revealed: false,
    baseline: false,
    forecast: null,
    outcome: null,
    graph: null,
    loading: false,
    error: null,
    outcomeLoading: false,
    outcomeError: null,
    requestId: 0,
  };

  const els = {
    caseSelect: $("#case-select"),
    status: $("#demo-status"),
    badge: $("#live-badge"),
    workbench: $("#workbench-link"),
    symbol: $("#stock-symbol"),
    title: $("#chart-title-text"),
    caseNote: $("#case-note"),
    predicted: $("#predicted-value"),
    actual: $("#actual-value"),
    chart: $("#chart"),
    reveal: $("#reveal"),
    baseline: $("#baseline"),
    ranking: $("#ranking-list"),
    rankingNote: $("#ranking-note"),
    peers: $("#peer-graph"),
  };

  const ns = "http://www.w3.org/2000/svg";

  function svgEl(tag, attributes = {}) {
    const node = document.createElementNS(ns, tag);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
    return node;
  }

  function escapeHTML(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function normalizeQuote(value, limit = 196) {
    const text = String(value ?? "").replace(/\s+/g, " ").trim();
    if (text.length <= limit) return text;
    const cut = text.slice(0, limit);
    const boundary = Math.max(cut.lastIndexOf("。"), cut.lastIndexOf("；"), cut.lastIndexOf("，"), cut.lastIndexOf(" "));
    return `${cut.slice(0, boundary > 80 ? boundary + 1 : limit)}…`;
  }

  function pickQuote(edge, source, keyword) {
    const raw = String(edge?.evidence || source?.text || "").replace(/\s+/g, " ").trim();
    if (!raw) return "";
    const parts = raw.split(/[。；]/).map((part) => part.trim()).filter(Boolean);
    const hit = parts.find((part) => part.includes(keyword));
    if (hit && hit.length >= 18) return normalizeQuote(`${hit}。`);
    return normalizeQuote(raw);
  }

  function formatPct(value, digits = 2) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    const sign = value > 0 ? "+" : value < 0 ? "−" : "";
    return `${sign}${Math.abs(value).toFixed(digits)}%`;
  }

  function formatAxis(value) {
    if (Math.abs(value) < 0.05) return "0%";
    return `${value > 0 ? "+" : "−"}${Math.abs(value).toFixed(Math.abs(value) < 10 ? 1 : 0)}%`;
  }

  function dateLabel(value) {
    if (!value) return "";
    const parts = String(value).split("-");
    return parts.length === 3 ? `${parts[1]}.${parts[2]}` : value;
  }

  function findPrediction(symbol = state.selected) {
    return state.forecast?.predictions?.find((row) => row.symbol === symbol) ?? null;
  }

  function findActual(symbol = state.selected) {
    return state.outcome?.outcomes?.find((row) => row.symbol === symbol)?.actual_pct ?? null;
  }

  function horizon() {
    return Number.isInteger(state.forecast?.horizon) ? state.forecast.horizon : 5;
  }

  function setStatus(text, tone = "") {
    if (!els.status) return;
    els.status.textContent = text;
    els.status.dataset.tone = tone;
  }

  function setBadge(text, ready = false) {
    if (!els.badge) return;
    els.badge.textContent = text;
    els.badge.classList.toggle("ready", ready);
  }

  async function getJSON(url, timeout = 30000) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeout);
    try {
      const response = await fetch(url, {
        signal: controller.signal,
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        let detail = "";
        try { detail = (await response.json())?.detail ?? ""; } catch { /* noop */ }
        throw new Error(detail || `研究服务返回 ${response.status}`);
      }
      return await response.json();
    } finally {
      window.clearTimeout(timer);
    }
  }

  function updateURL() {
    const url = new URL(window.location.href);
    url.searchParams.set("date", state.caseKey);
    url.searchParams.set("symbol", state.selected);
    window.history.replaceState({}, "", url);
  }

  function updateWorkbench() {
    if (!els.workbench) return;
    const symbols = CASES[state.caseKey].symbols.join(",");
    els.workbench.href = `/app?view=forecast&date=${encodeURIComponent(state.caseKey)}&symbols=${encodeURIComponent(symbols)}`;
  }

  function updateReveal() {
    const actual = findActual();
    const available = Array.isArray(actual) && actual.some((value) => typeof value === "number" && Number.isFinite(value));
    els.reveal.disabled = state.loading || state.outcomeLoading || Boolean(state.error) ||
      !findPrediction() || (!state.revealed && !state.forecast?.outcome_available);
    els.reveal.textContent = state.outcomeLoading ? "正在读取实际走势…" :
      state.revealed ? "收起实际走势" : "揭晓实际走势";
    els.reveal.setAttribute("aria-pressed", String(state.revealed));
    const h = horizon();
    const actualValue = available && state.revealed ? actual[h - 1] : null;
    if (state.revealed && actualValue !== null) {
      els.actual.textContent = formatPct(actualValue);
      els.actual.classList.remove("is-hidden");
    } else {
      els.actual.textContent = "—";
      els.actual.classList.add("is-hidden");
    }
    const prediction = findPrediction();
    const baseline = prediction?.price_volume_forecast_pct;
    const hasBaseline = Array.isArray(baseline) && baseline.some((value) => typeof value === "number" && Number.isFinite(value));
    els.baseline.disabled = state.loading || Boolean(state.error) || !hasBaseline;
    if (!hasBaseline) state.baseline = false;
    els.baseline.checked = state.baseline;
  }

  function renderRanking() {
    if (state.loading) {
      els.ranking.innerHTML = '<div class="ranking-empty">正在读取归档…</div>';
      return;
    }
    if (state.error || !state.forecast) {
      els.ranking.innerHTML = '<div class="ranking-empty">本案例暂时没有可读取的候选。</div>';
      return;
    }
    const h = horizon();
    const caseDef = CASES[state.caseKey];
    els.ranking.innerHTML = "";
    caseDef.symbols.forEach((symbol) => {
      const prediction = findPrediction(symbol);
      if (!prediction) return;
      const actual = state.revealed ? findActual(symbol) : null;
      const actualValue = Array.isArray(actual) ? actual[h - 1] : null;
      const button = document.createElement("button");
      button.type = "button";
      button.className = `ranking-item${symbol === state.selected ? " active" : ""}`;
      button.dataset.symbol = symbol;
      button.innerHTML = `
        <span class="ranking-index">${String(Number.isInteger(prediction.rank) ? prediction.rank : "—").padStart(2, "0")}</span>
        <span class="ranking-name"><strong>${escapeHTML(prediction.name)}</strong><small>${escapeHTML(prediction.symbol)}</small></span>
        <span class="ranking-value">
          <b>${formatPct(prediction.forecast_pct?.[h - 1])}</b><small>预测</small>
          ${state.revealed ? `<b class="actual">${formatPct(actualValue)}</b><small>实际</small>` : ""}
        </span>`;
      button.addEventListener("click", () => {
        state.selected = symbol;
        updateURL();
        renderAll();
      });
      els.ranking.append(button);
    });
    els.rankingNote.textContent = `${caseDef.symbols.length} 只 · 第 ${h} 日累计`;
  }

  function renderCandidateComparison() {
    const card = $("#replay-comparison");
    if (!card) return;
    const note = $("#replay-comparison-note");
    card.hidden = true;
    note.textContent = "";
    if (!state.forecast || state.error) return;
    const day = horizon() - 1;
    const candidates = CASES[state.caseKey].symbols.map((symbol) => findPrediction(symbol));
    if (candidates.some((row) => !Number.isFinite(row?.forecast_pct?.[day]) ||
      !Number.isFinite(row?.price_volume_forecast_pct?.[day]))) {
      note.textContent = "部分候选缺少同日量价基线，不比较两种排序。";
      return;
    }
    const sort = (key) => [...candidates].sort((a, b) =>
      b[key][day] - a[key][day] || a.symbol.localeCompare(b.symbol));
    const label = (rows, key) => rows.map((row) => `${row.name} ${formatPct(row[key][day])}`).join("、");
    const baseline = sort("price_volume_forecast_pct");
    const graph = sort("forecast_pct");
    $("#replay-baseline-order").textContent = label(baseline, "price_volume_forecast_pct");
    $("#replay-graph-order").textContent = label(graph, "forecast_pct");
    const hasTies = ["price_volume_forecast_pct", "forecast_pct"].some((key) =>
      new Set(candidates.map((row) => row[key][day])).size !== candidates.length);
    const changed = !hasTies && baseline.some((row, index) => row.symbol !== graph[index].symbol);
    note.textContent = (hasTies ? "预测有并列。" : changed ? "加入图谱后，本例的预测顺序改变。" :
      "本例的预测顺序不变。") + " 两组都是预测，实际走势另行揭晓。";
    card.hidden = false;
  }

  function renderEvidence() {
    if (state.loading) {
      els.peers.innerHTML = '<div class="peer-empty">正在读取同行证据…</div>';
      return;
    }
    if (state.error || !state.graph) {
      els.peers.innerHTML = '<div class="peer-empty">本案例暂时没有可读取的原文证据。</div>';
      return;
    }
    const graph = state.graph;
    const caseDef = CASES[state.caseKey];
    const nodes = new Map((graph.nodes ?? []).map((node) => [node.id, node]));
    const sources = new Map((graph.sources ?? []).map((source) => [source.id, source]));
    const edges = graph.edges ?? [];
    const companies = caseDef.symbols.map((symbol) => {
      const id = `issuer:${symbol}`;
      return { symbol, id, node: nodes.get(id) };
    });
    const productIds = [...new Set(edges
      .filter((edge) => companies.every((company) => edges.some((candidate) => candidate.source === company.id && candidate.target === edge.target)))
      .map((edge) => edge.target))];
    const products = productIds
      .map((id) => nodes.get(id))
      .filter((node) => node && node.type === "Product" && node.id === caseDef.target);
    const fallbackLabel = "无共同业务证据";
    const productLabel = products.length ? products.map((node) => node.label).join(" / ") : fallbackLabel;
    const productIdSet = new Set(products.map((node) => node.id));
    const cards = companies.map((company) => {
      const companyEdges = edges.filter((edge) => edge.source === company.id);
      const edge = companyEdges.find((candidate) => productIdSet.has(candidate.target));
      const source = edge ? sources.get(edge.source_ids?.[0]) : null;
      const name = company.node?.label ?? company.symbol;
      const quote = pickQuote(edge, source, caseDef.keyword);
      const href = window.FinView.sourceURL(source, state.caseKey);
      return `
        <article class="peer-card${company.symbol === state.selected ? " is-current" : ""}">
          <div class="peer-card-head">
            <button class="peer-pick" type="button" data-symbol="${escapeHTML(company.symbol)}">${escapeHTML(name)}</button>
            <span>${escapeHTML(company.symbol)}</span>
          </div>
          <blockquote>“${escapeHTML(quote || "暂无原文摘录")}”</blockquote>
          ${href ? `<a href="${escapeHTML(href)}" target="_blank" rel="noreferrer">${escapeHTML(source.title || "财报原文")} · 第 ${escapeHTML(source.page ?? "—")} 页 ↗</a>` : ""}
        </article>`;
    }).join("");
    els.peers.innerHTML = `<div class="peer-product">${escapeHTML(productLabel)}</div>${cards}`;
    $$(".peer-pick", els.peers).forEach((button) => {
      button.addEventListener("click", () => {
        state.selected = button.dataset.symbol;
        updateURL();
        renderAll();
      });
    });
  }

  function chartLinePath(points, x, y) {
    let path = "";
    let open = false;
    points.forEach((point) => {
      if (typeof point.value !== "number" || !Number.isFinite(point.value)) {
        open = false;
        return;
      }
      path += `${open ? " L" : " M"}${x(point.x).toFixed(2)} ${y(point.value).toFixed(2)}`;
      open = true;
    });
    return path.trim();
  }

  function niceTicks(low, high, target = 4) {
    const span = Math.max(0.01, high - low);
    const raw = span / target;
    const power = Math.pow(10, Math.floor(Math.log10(raw)));
    const candidates = [1, 2, 2.5, 5, 10].map((value) => value * power);
    const step = candidates.find((value) => span / value <= target + 1) ?? power * 10;
    const first = Math.ceil(low / step) * step;
    const ticks = [];
    for (let value = first; value <= high + step * 0.001; value += step) {
      ticks.push(Number(value.toFixed(10)));
    }
    return ticks;
  }

  function renderChart() {
    const host = els.chart;
    if (!host) return;
    host.innerHTML = "";
    if (state.loading) {
      host.appendChild(chartMessage("正在读取归档行情…"));
      return;
    }
    if (state.error || !state.forecast) {
      host.appendChild(chartMessage("归档行情暂不可用"));
      return;
    }
    const prediction = findPrediction();
    const history = state.forecast.history?.find((row) => row.symbol === state.selected);
    if (!prediction || !history || !history.close?.length) {
      host.appendChild(chartMessage("这只股票在这一天没有可展示的行情。"));
      return;
    }
    const h = horizon();
    const width = Math.max(320, Math.round(host.clientWidth || 720));
    const height = Math.max(286, Math.min(430, Math.round(width * 0.53)));
    const pad = { top: 26, right: 82, bottom: 38, left: 48 };
    const plotW = Math.max(120, width - pad.left - pad.right);
    const plotH = Math.max(140, height - pad.top - pad.bottom);
    const histStart = Math.max(0, history.close.length - 12);
    const histDates = history.dates.slice(histStart);
    const histClose = history.close.slice(histStart);
    const histLength = histClose.length;
    const totalSteps = (histLength - 1) + h;
    const asOfClose = histClose[histLength - 1];
    const historyPoints = histDates.map((date, index) => ({
      x: index - (histLength - 1),
      value: typeof histClose[index] === "number" ? (histClose[index] / asOfClose - 1) * 100 : null,
      date,
    }));
    const forecastPoints = (prediction.forecast_pct ?? []).slice(0, h).map((value, index) => ({
      x: index + 1,
      value: typeof value === "number" ? value : null,
      date: state.forecast.forecast_dates?.[index],
    }));
    const actualValues = state.revealed ? (findActual() ?? []) : [];
    const actualPoints = actualValues.slice(0, h).map((value, index) => ({
      x: index + 1,
      value: typeof value === "number" ? value : null,
      date: state.outcome?.dates?.[index],
    }));
    const baselineValues = state.baseline ? (prediction.price_volume_forecast_pct ?? []) : [];
    const baselinePoints = baselineValues.slice(0, h).map((value, index) => ({
      x: index + 1,
      value: typeof value === "number" ? value : null,
    }));

    const visibleValues = [
      ...historyPoints.map((point) => point.value),
      ...forecastPoints.map((point) => point.value),
      ...actualPoints.map((point) => point.value),
      ...baselinePoints.map((point) => point.value),
    ].filter((value) => typeof value === "number" && Number.isFinite(value));
    let low = Math.min(0, ...visibleValues);
    let high = Math.max(0, ...visibleValues);
    const span = Math.max(4, high - low);
    low -= span * 0.12;
    high += span * 0.12;
    const x = (value) => pad.left + ((value + (histLength - 1)) / totalSteps) * plotW;
    const y = (value) => pad.top + ((high - value) / (high - low)) * plotH;

    const svg = svgEl("svg", {
      viewBox: `0 0 ${width} ${height}`,
      role: "img",
      "aria-label": `${prediction.name}：${state.forecast.as_of} 收盘后五日预测 ${formatPct(prediction.forecast_pct?.[h - 1])}${
        state.revealed && actualValues.length ? `；实际 ${formatPct(actualValues[h - 1])}` : ""
      }`,
    });
    const title = svgEl("title");
    title.textContent = `${prediction.name} 的历史、预测与实际走势`;
    svg.appendChild(title);

    const ticks = niceTicks(low, high);
    ticks.forEach((value) => {
      const yy = y(value);
      svg.appendChild(svgEl("line", { class: "chart-grid", x1: pad.left, x2: width - pad.right, y1: yy, y2: yy }));
      const label = svgEl("text", { x: pad.left - 8, y: yy + 3, "text-anchor": "end" });
      label.textContent = formatAxis(value);
      svg.appendChild(label);
    });

    const zeroY = y(0);
    const t0X = x(0);
    const windowEnd = x(h);
    svg.appendChild(svgEl("rect", {
      class: "chart-window",
      x: t0X,
      y: pad.top,
      width: Math.max(0, windowEnd - t0X),
      height: plotH,
    }));
    const windowLabel = svgEl("text", { class: "window-label", x: t0X + 7, y: pad.top + 12 });
    windowLabel.textContent = "预测窗口";
    svg.appendChild(windowLabel);
    svg.appendChild(svgEl("line", { class: "chart-zero", x1: pad.left, x2: width - pad.right, y1: zeroY, y2: zeroY }));
    svg.appendChild(svgEl("line", { class: "chart-t0", x1: t0X, x2: t0X, y1: pad.top, y2: pad.top + plotH }));

    const historyPath = chartLinePath(historyPoints, x, y);
    if (historyPath) svg.appendChild(svgEl("path", { class: "history-line", d: historyPath }));
    if (baselinePoints.length) {
      const baselinePath = chartLinePath([{x:0,value:0}, ...baselinePoints], x, y);
      if (baselinePath) svg.appendChild(svgEl("path", { class: "baseline-line", d: baselinePath }));
    }
    const forecastPath = chartLinePath([{x:0,value:0}, ...forecastPoints], x, y);
    if (forecastPath) svg.appendChild(svgEl("path", { class: "forecast-line", d: forecastPath }));
    if (actualPoints.length) {
      const actualPath = chartLinePath([{x:0,value:0}, ...actualPoints], x, y);
      if (actualPath) svg.appendChild(svgEl("path", { class: "actual-line", d: actualPath }));
    }

    const firstDate = histDates[0];
    const middleDate = histDates[Math.floor((histLength - 1) / 2)];
    [
      [x(-(histLength - 1)), firstDate, "start"],
      [x(-(histLength - 1) / 2), middleDate, "middle"],
      [t0X, "T0", "middle"],
    ].forEach(([xx, text, anchor]) => {
      const label = svgEl("text", { x: xx, y: height - 16, "text-anchor": anchor });
      label.textContent = dateLabel(text);
      svg.appendChild(label);
    });
    const showEveryForecast = x(1) - t0X >= 38;
    forecastPoints.forEach((point, index) => {
      if (!showEveryForecast && index !== forecastPoints.length - 1) return;
      const label = svgEl("text", { x: x(point.x), y: height - 16, "text-anchor": "middle" });
      label.textContent = `第${index + 1}日`;
      svg.appendChild(label);
    });

    function addEndpoint(points, className, labelClass, shift = 0) {
      const last = [...points].reverse().find((point) => typeof point.value === "number" && Number.isFinite(point.value));
      if (!last) return;
      const cx = x(last.x);
      const cy = y(last.value);
      svg.appendChild(svgEl("circle", { class: `series-end ${className}`, cx, cy, r: 3.2 }));
      const text = svgEl("text", {
        class: `end-label ${labelClass}`,
        x: Math.min(width - 4, cx + 9),
        y: cy + 3.5 + shift,
      });
      text.textContent = formatPct(last.value);
      svg.appendChild(text);
    }
    addEndpoint(forecastPoints, "forecast-line", "forecast");
    const delta = y(actualPoints.at(-1)?.value) - y(forecastPoints.at(-1)?.value);
    const offset = Math.abs(delta) < 17 ? (delta < 0 ? -17 : 17) - delta : 0;
    addEndpoint(actualPoints, "actual-line", "actual", offset);

    host.appendChild(svg);
  }

  function chartMessage(text) {
    const host = els.chart;
    const width = Math.max(320, Math.round(host.clientWidth || 720));
    const svg = svgEl("svg", { viewBox: `0 0 ${width} 220`, role: "img", "aria-label": text });
    const label = svgEl("text", { class: "chart-empty", x: width / 2, y: 108, "text-anchor": "middle" });
    label.textContent = text;
    svg.appendChild(label);
    return svg;
  }

  function renderAll() {
    const caseDef = CASES[state.caseKey];
    const prediction = findPrediction();
    const h = horizon();
    if (prediction) {
      els.symbol.textContent = prediction.symbol;
      els.title.textContent = prediction.name;
      els.caseNote.textContent = caseDef.note;
      els.predicted.textContent = formatPct(prediction.forecast_pct?.[h - 1]);
    }
    else {
      els.symbol.textContent = "";
      els.title.textContent = state.loading ? "读取中" : "暂无预测";
      els.caseNote.textContent = caseDef.note;
      els.predicted.textContent = "—";
    }
    renderRanking();
    renderCandidateComparison();
    renderEvidence();
    renderChart();
    updateReveal();
    updateWorkbench();
    document.dispatchEvent(new CustomEvent("fin:case", { detail: { state, info: caseDef } }));
    if (state.loading) {
      setStatus("正在读取归档…");
      setBadge("Loading");
    } else if (state.error) {
      setStatus(`归档服务未连接：${state.error}`, "error");
      setBadge("Offline");
    } else if (state.outcomeError) {
      setStatus(state.outcomeError, "error");
    } else if (state.revealed) {
      setStatus("实际走势已揭晓 · 数据来自归档行情", "ok");
      setBadge("Revealed", true);
    } else {
      setStatus(`已载入归档 · ${caseDef.symbols.length} 只候选 · ${h} 日窗口`, "ok");
      setBadge("Ready", true);
    }
  }

  async function loadCase() {
    const requestId = ++state.requestId;
    state.loading = true;
    state.outcomeLoading = false;
    state.outcomeError = null;
    state.error = null;
    state.revealed = false;
    state.baseline = false;
    state.forecast = null;
    state.outcome = null;
    state.graph = null;
    renderAll();
    const caseDef = CASES[state.caseKey];
    try {
      const date = encodeURIComponent(state.caseKey);
      const symbols = encodeURIComponent(caseDef.symbols.join(","));
      const [forecast, graph] = await Promise.all([
        getJSON(`/api/forecast/${date}`),
        getJSON(`/api/stocks/business-context?as_of=${date}&symbols=${symbols}`),
      ]);
      if (requestId !== state.requestId) return;
      if (forecast?.as_of !== state.caseKey || graph?.as_of !== state.caseKey ||
          !Array.isArray(forecast.predictions) || !Array.isArray(graph.edges)) throw new Error("档案与研究日不匹配");
      state.forecast = forecast;
      state.graph = graph;
      if (!caseDef.symbols.includes(state.selected)) state.selected = caseDef.symbols[0];
      if (!findPrediction(state.selected)) {
        const first = caseDef.symbols.find((symbol) => forecast.predictions?.some((row) => row.symbol === symbol));
        if (first) state.selected = first;
      }
      state.loading = false;
      updateURL();
      renderAll();
    } catch (error) {
      if (requestId !== state.requestId) return;
      state.loading = false;
      state.error = error?.message || "未知错误";
      renderAll();
    }
  }

  function selectCase(key) {
    if (!Object.hasOwn(CASES, key)) return;
    state.caseKey = key;
    state.selected = CASES[key].symbols[0];
    loadCase();
  }

  function bindDemo() {
    els.caseSelect?.addEventListener("change", (event) => selectCase(event.target.value));
    els.reveal?.addEventListener("click", async () => {
      if (state.revealed) {
        state.revealed = false;
        renderAll();
        return;
      }
      const requestId = state.requestId;
      state.outcomeError = null;
      if (!state.outcome) {
        state.outcomeLoading = true;
        renderAll();
        try {
          const result = await getJSON(`/api/forecast/${encodeURIComponent(state.caseKey)}/outcome`);
          if (requestId !== state.requestId) return;
          if (result.as_of !== state.caseKey || !Array.isArray(result.outcomes)) throw new Error("回放日期不匹配");
          state.outcome = result;
        } catch {
          if (requestId !== state.requestId) return;
          state.outcomeError = "实际走势暂未读到，可以重试。";
        } finally {
          if (requestId === state.requestId) state.outcomeLoading = false;
        }
      }
      if (requestId !== state.requestId) return;
      state.revealed = Boolean(state.outcome);
      if (state.revealed) state.baseline = false;
      renderAll();
    });
    els.baseline?.addEventListener("change", (event) => {
      state.baseline = event.target.checked;
      renderChart();
    });
    window.addEventListener("resize", (() => {
      let timer = 0;
      return () => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => {
          if (state.forecast) renderChart();
        }, 160);
      };
    })());
  }

  async function bindCutoffProof() {
    const select = $("#evidence-cutoff");
    if (!select) return;
    const result = $("#evidence-cutoff-result");
    const quote = $("#evidence-cutoff-quote");
    const slider = $("#evidence-slider");
    const ticks = $("#week-dates");
    const links = $("#cutoff-links");
    const dates = Array.from(select.options, option => option.value);
    const cache = new Map();
    const { el, iso, sourceURL } = window.FinView;
    const firms = [["issuer:300502.SZ", "新易盛"], ["issuer:300394.SZ", "天孚通信"]];
    let requestId = 0;
    function evidence(graph, date, source, name) {
      const eligible = graph.edges.filter(edge => edge.target === "transceiver" &&
        edge.source === source && iso(edge.available_at) && edge.available_at <= date);
      if (!eligible.length) return { name };
      const edge = eligible.sort((a,b) => b.available_at.localeCompare(a.available_at))[0];
      const record = graph.sources.find(item => edge.source_ids.includes(item.id) &&
        sourceURL(item,date) && iso(item.published_at) && item.published_at <= date);
      if (!record) throw Error("无法核对来源日期");
      return { name, edge, record };
    }
    function draw(graph, date) {
      const rows = firms.map(([source, name]) => evidence(graph,date,source,name));
      const included = rows.filter(r => r.record);
      result.textContent = date.slice(5).replace("-"," 月 ")+" 日 · "+
        (included.length ? included.map(r=>r.name).join("、")+"入选" : "暂无可核验的同行");
      for (const {name, edge, record} of rows) {
        const line = el("div", "week-link");
        line.append(el("b","",name),el("i"),el("span","","光模块"));
        if (record) {
          const link = el("a","",record.title+" · 第 "+record.page+" 页 ↗");
          link.href = sourceURL(record,date);
          link.target = "_blank"; link.rel = "noopener noreferrer";
          link.setAttribute("aria-label",name+"，"+record.published_at+" 披露，"+link.textContent);
          if (name === "天孚通信") {
            link.id = "evidence-cutoff-source";
            quote.textContent = pickQuote(edge, record, "光模块");
            quote.hidden = !quote.textContent;
          }
          line.append(link);
        } else {
          line.classList.add("unconfirmed");
          line.append(el("span","","证据不足，暂不入选"));
        }
        links.append(line);
      }
    }
    async function update(index) {
      const date = dates[index];
      if (!date) return;
      select.selectedIndex = index;
      slider.value = String(index);
      slider.setAttribute("aria-valuetext", date.slice(0,4)+"年8月"+date.slice(-2)+"日");
      Array.from(ticks.children).forEach((button, i)=>button.setAttribute("aria-pressed", String(i===index)));
      const id = ++requestId;
      // Clear the later evidence synchronously, before an earlier day's response arrives.
      links.replaceChildren();
      quote.hidden = true;
      quote.textContent = "";
      result.textContent = "正在读取该日的业务证据…";
      try {
        if (!cache.has(date)) {
          const params = new URLSearchParams({ as_of: date, symbols: "300394.SZ,300502.SZ" });
          const graph = await getJSON(`/api/stocks/business-context?${params}`);
          if (graph.as_of !== date) throw Error("证据日期不匹配");
          cache.set(date, graph);
        }
        if (id === requestId) draw(cache.get(date), date);
      } catch {
        if (id !== requestId) return;
        cache.delete(date);
        links.replaceChildren();
        quote.hidden = true;
        quote.textContent = "";
        result.textContent = "暂时无法核对这一天。点日期重试。";
      }
    }
    dates.forEach((date, i) => {
      const button = el("button","",date.slice(5).replace("-","/"));
      button.type = "button";
      button.addEventListener("click", () => update(i));
      ticks.append(button);
    });
    slider.max = String(dates.length-1);
    slider.addEventListener("input", () => update(slider.valueAsNumber));
    select.addEventListener("change", () => update(select.selectedIndex));
    await update(select.selectedIndex);
  }

  async function bindBacktestProof() {
    const select = $("#backtest-window");
    if (!select) return;
    const result = $("#backtest-result");
    const table = $("#backtest-table");
    const body = $("#backtest-rows");
    const terms = $("#backtest-terms");
    result.textContent = "正在读取回测归档…";
    try {
      const report = await getJSON("/api/forecast/course-backtest");
      const byYear = new Map(report.windows.map((window) => [window.year, window]));
      if (!byYear.size) throw new Error("没有回测窗口");
      for (const [year, window] of byYear) {
        const option = document.createElement("option");
        option.value = year;
        option.textContent = `${window.start} 至 ${window.end}`;
        select.append(option);
      }
      select.value = [...byYear.keys()].at(-1);
      function render() {
        const window = byYear.get(select.value);
        if (!window) return;
        const gap = window.graph_minus_price_volume_pp;
        const direction = gap > 0 ? "高" : gap < 0 ? "低" : "相同";
        result.textContent = gap === 0 ? "图谱组与仅量价组的模拟净收益相同。" :
          `图谱组比仅量价组${direction} ${Math.abs(gap).toFixed(2)} 个百分点。`;
        const graph = window.rows.find(row => row.id === "with_graph");
        if (Number.isFinite(graph?.net_return_pct)) {
          result.textContent = "图谱组扣费后净收益 " + formatPct(graph.net_return_pct) + "。" + result.textContent;
        }
        const rows = window.rows.map((row) => {
          const line = document.createElement("tr");
          for (const value of [row.label, formatPct(row.net_return_pct), formatPct(row.max_drawdown_pct)]) {
            const cell = document.createElement("td");
            cell.textContent = value;
            line.append(cell);
          }
          return line;
        });
        body.replaceChildren(...rows);
        const t = window.terms;
        const execution = t.execution === "next_session_close" ? "下一交易日收盘成交" : "按归档成交规则";
        terms.textContent = `模型组取前 ${t.top_k} 只，每 ${t.decision_every_sessions} 个交易日决策；${execution}，单边费率 ${(100 * t.cost_rate_per_side).toFixed(2)}%，单笔最低 ${t.min_cost_cny} 元。`;
        table.hidden = false;
      }
      render();
      select.onchange = render;
      select.disabled = false;
    } catch {
      select.replaceChildren();
      select.disabled = true;
      table.hidden = true;
      result.textContent = "回测归档未能加载。";
      const retry = window.FinView.el("button","retry-read","重新读取回测");
      retry.type = "button";
      retry.onclick = bindBacktestProof;
      result.append(retry);
    }
  }

  function initReveal() {
    const reveal = $$(".reveal");
    if (!("IntersectionObserver" in window)) {
      reveal.forEach((element) => element.classList.add("in"));
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("in");
        observer.unobserve(entry.target);
      });
    }, { threshold: 0.1 });
    reveal.forEach((element) => observer.observe(element));
  }

  function initNav() {
    const links = $$('.nav a[href^="#"]');
    const sections = links.map(link => document.getElementById(link.hash.slice(1)));
    let scheduled = false;
    function sync() {
      scheduled = false;
      const mark = Math.min(215, innerHeight * .28);
      let active = -1;
      sections.forEach((section, index) => {
        if (!section) return;
        const rect = section.getBoundingClientRect();
        if (rect.top <= mark && (rect.bottom > mark || section.id === "backtest-title")) active = index;
      });
      if (scrollY + innerHeight >= document.documentElement.scrollHeight - 2) active = sections.length - 1;
      links.forEach((link,index) => {
        link.classList.toggle("active", index === active);
        if (index === active) link.setAttribute("aria-current", "location");
        else link.removeAttribute("aria-current");
      });
    }
    function queue() {
      if (!scheduled) { scheduled = true; requestAnimationFrame(sync); }
    }
    window.addEventListener("scroll",queue,{passive:true});
    window.addEventListener("resize",queue);
    if ("ResizeObserver" in window) new ResizeObserver(queue).observe(document.body);
    sync();
  }

  function init() {
    const params = new URLSearchParams(window.location.search);
    const requestedDate = params.get("date");
    if (Object.hasOwn(CASES, requestedDate)) {
      state.caseKey = requestedDate;
      state.selected = CASES[requestedDate].symbols[0];
    }
    const requestedSymbol = params.get("symbol");
    if (requestedSymbol && CASES[state.caseKey].symbols.includes(requestedSymbol)) state.selected = requestedSymbol;
    if (els.caseSelect) els.caseSelect.value = state.caseKey;
    bindDemo();
    bindCutoffProof();
    bindBacktestProof();
    initReveal();
    initNav();
    loadCase();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
