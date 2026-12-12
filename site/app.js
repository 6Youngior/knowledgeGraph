(() => {
  "use strict";

  const CASES = {
    "2026-10-19": {
      label: "2026-10-19 · 液冷",
      note: "液冷设备与系统 · 高澜股份 vs 中科曙光",
      product: "液冷设备与系统",
      keyword: "液冷",
      symbols: ["300499.SZ", "603019.SH"],
    },
    "2026-08-24": {
      label: "2026-08-24 · 光模块",
      note: "光模块 · 天孚通信 vs 新易盛",
      product: "光模块",
      keyword: "光模块",
      symbols: ["300394.SZ", "300502.SZ"],
    },
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  const state = {
    caseKey: "2026-10-19",
    selected: "300499.SZ",
    revealed: false,
    baseline: false,
    forecast: null,
    outcome: null,
    graph: null,
    loading: false,
    error: null,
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
    note: $("#demo-note"),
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
    els.reveal.disabled = state.loading || Boolean(state.error) || !available;
    els.reveal.textContent = state.revealed ? "收起实际走势" : "揭晓实际走势";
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
        <span class="ranking-index">${String(prediction.rank ?? "—").padStart(2, "0")}</span>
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
      .filter((node) => node && node.type === "Product");
    const fallbackLabel = caseDef.product;
    const productLabel = products.length ? products.map((node) => node.label).join(" / ") : fallbackLabel;
    const productIdSet = new Set(products.map((node) => node.id));
    const cards = companies.map((company) => {
      const companyEdges = edges.filter((edge) => edge.source === company.id);
      const edge = companyEdges.find((candidate) => productIdSet.has(candidate.target)) ?? companyEdges[0];
      const source = edge ? sources.get(edge.source_ids?.[0]) : null;
      const name = company.node?.label ?? company.symbol;
      const quote = pickQuote(edge, source, caseDef.keyword);
      const href = source?.url ?? "";
      return `
        <article class="peer-card${company.symbol === state.selected ? " is-current" : ""}">
          <div class="peer-card-head">
            <button class="peer-pick" type="button" data-symbol="${escapeHTML(company.symbol)}">${escapeHTML(name)}</button>
            <span>${escapeHTML(company.symbol)}</span>
          </div>
          <blockquote>“${escapeHTML(quote || "暂无原文摘录")}”</blockquote>
          ${source ? `<a href="${escapeHTML(href)}" target="_blank" rel="noreferrer">${escapeHTML(source.title || "财报原文")} · 第 ${escapeHTML(source.page ?? "—")} 页 ↗</a>` : ""}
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
      const baselinePath = chartLinePath(baselinePoints, x, y);
      if (baselinePath) svg.appendChild(svgEl("path", { class: "baseline-line", d: baselinePath }));
    }
    const forecastPath = chartLinePath(forecastPoints, x, y);
    if (forecastPath) svg.appendChild(svgEl("path", { class: "forecast-line", d: forecastPath }));
    if (actualPoints.length) {
      const actualPath = chartLinePath(actualPoints, x, y);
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
    const showEveryForecast = width >= 560;
    forecastPoints.forEach((point, index) => {
      if (!showEveryForecast && index !== 0 && index !== forecastPoints.length - 1) return;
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
    addEndpoint(actualPoints, "actual-line", "actual", actualPoints.length && forecastPoints.length ? 12 : 0);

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
    renderRanking();
    renderEvidence();
    renderChart();
    updateReveal();
    updateWorkbench();
    if (state.loading) {
      setStatus("正在读取归档…");
      setBadge("Loading");
    } else if (state.error) {
      setStatus(`归档服务未连接：${state.error}`, "error");
      setBadge("Offline");
    } else if (state.revealed) {
      setStatus("实际走势已揭晓 · 数据来自归档行情", "ok");
      setBadge("Revealed", true);
    } else {
      setStatus(`已载入归档 · ${caseDef.symbols.length} 只候选 · ${h} 日窗口`, "ok");
      setBadge("Ready", true);
    }
  }

  async function loadCase() {
    state.loading = true;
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
      const [forecast, outcome, graph] = await Promise.all([
        getJSON(`/api/forecast/${date}`),
        getJSON(`/api/forecast/${date}/outcome`).catch(() => null),
        getJSON(`/api/stocks/business-context?as_of=${date}&symbols=${symbols}`),
      ]);
      state.forecast = forecast;
      state.outcome = outcome;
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
      state.loading = false;
      state.error = error?.message || "未知错误";
      renderAll();
    }
  }

  function selectCase(key) {
    if (!CASES[key]) return;
    state.caseKey = key;
    state.selected = CASES[key].symbols[0];
    loadCase();
  }

  function bindDemo() {
    els.caseSelect?.addEventListener("change", (event) => selectCase(event.target.value));
    els.reveal?.addEventListener("click", () => {
      state.revealed = !state.revealed;
      if (state.revealed) state.baseline = false;
      if (els.baseline) els.baseline.checked = state.baseline;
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

  function initTopbarTone() {
    const replay = document.querySelector("#replay");
    const topbar = document.querySelector(".topbar");
    if (!replay || !topbar) return;
    const update = () => {
      const rect = replay.getBoundingClientRect();
      const height = topbar.offsetHeight || 58;
      document.body.classList.toggle("dark-topbar", rect.top <= height + 12 && rect.bottom > height);
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
  }

  function initNav() {
    const links = $$(".nav a");
    const sections = links.map((link) => document.querySelector(link.getAttribute("href"))).filter(Boolean);
    if (!("IntersectionObserver" in window) || sections.length === 0) return;
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        links.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === `#${entry.target.id}`));
      });
    }, { rootMargin: "-26% 0px -64% 0px" });
    sections.forEach((section) => observer.observe(section));
  }

  function init() {
    const params = new URLSearchParams(window.location.search);
    const requestedDate = params.get("date");
    if (requestedDate && CASES[requestedDate]) state.caseKey = requestedDate;
    const requestedSymbol = params.get("symbol");
    if (requestedSymbol && CASES[state.caseKey].symbols.includes(requestedSymbol)) state.selected = requestedSymbol;
    if (els.caseSelect) els.caseSelect.value = state.caseKey;
    bindDemo();
    initReveal();
    initNav();
    initTopbarTone();
    loadCase();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
