/* Two-company comparison; consumes the same as-of snapshot as the replay. */
(() => {
  "use strict";
  const {el, pct, plot, sourceURL} = window.FinView;
  const $ = id => document.getElementById(id);
  const tabs = [...document.querySelectorAll("[data-compare]")];
  const host = $("plotter");
  let mode = "graph", latest, previousDay;
  function renderPath(state, info, candidates) {
    const container = $("source-path");
    container.replaceChildren();
    const {edges = [],sources = [],nodes = []} = state.graph || {};
    const product = nodes.find(node => node.type === "Product" && node.id === info.target &&
      candidates.every(row => edges.some(edge => edge.source === "issuer:" + row.symbol && edge.target === node.id)));
    if (!product) { container.textContent = "这两家公司暂无可核验的共同业务。"; return; }
    const path = el("div","graph-path");
    const snippets = el("div","source-pair");
    for (const [i,row] of candidates.entries()) {
      const edge = edges.find(e => e.target === product.id && e.source === "issuer:" + row.symbol);
      const record = sources.find(s => edge.source_ids?.includes(s.id) && sourceURL(s,state.caseKey));
      if (!record) { container.textContent = "本案例缺少可核验的财报出处。"; return; }
      if (i === 1) path.append(el("span","business-node",product.label));
      const which = el("a","issuer-node",row.name);
      which.href = sourceURL(record,state.caseKey);
      which.target = "_blank"; which.rel = "noopener noreferrer";
      which.append(el("small","", "第 " + record.page + " 页 ↗"));
      which.title = record.title + " · " + record.available_at;
      path.append(which);
      const text = (edge.evidence || record.text || "").replace(/\s+/g," ").trim();
      const hit = Math.max(0,text.indexOf(info.keyword));
      const start = Math.max(0,Math.min(hit - 18,text.length - 47));
      const end = Math.min(text.length,start + 47);
      const excerpt = el("blockquote");
      excerpt.append(start ? "…" : "",text.slice(start,hit));
      if (text.includes(info.keyword)) excerpt.append(el("mark","",info.keyword),text.slice(hit+info.keyword.length,end));
      else excerpt.append(text.slice(hit,end));
      if (end < text.length) excerpt.append("…");
      const details = el("details","source-detail");
      const summary = el("summary","",record.available_at + " 披露");
      details.append(summary,el("p","",text));
      const snippet = el("div");
      snippet.append(excerpt,details);
      snippets.append(snippet);
    }
    container.append(path,snippets);
  }
  function showSummary(state, info, candidates) {
    const panel = $("archive-brief");
    panel.replaceChildren();
    const day = state.caseKey;
    const label = el("div","archive-stamp","归档案例  /  " + day.replaceAll("-", ".") + " 收盘后");
    const [a,b] = candidates;
    const title = el("h3");
    title.append(a.name + "和" + b.name + "，",el("span","", "未来五天谁更强？"));
    const answer = el("p");
    const delta = a.forecast_pct[4] - b.forecast_pct[4];
    const other = a.price_volume_forecast_pct?.[4] - b.price_volume_forecast_pct?.[4];
    if ([a,b].every(p=>Number.isFinite(p.forecast_pct?.[4]) && Number.isFinite(p.price_volume_forecast_pct?.[4])) && delta && other) {
      answer.append("只看量价，",el("b","",other > 0 ? a.name : b.name),"领先。加入",
        "同行图谱后，",el("b","",delta > 0 ? a.name : b.name),
        delta * other > 0 ? "仍领先" : "反超","，第五日预测高出 ",
        el("strong","",Math.abs(delta).toFixed(2))," 个百分点。");
    } else answer.textContent = "对照相同研究日的五日预测和财报出处。";
    panel.append(label,title,answer);
  }
  function draw() {
    if (!latest) return;
    const {state,info,candidates} = latest;
    const actual = mode === "actual" && state.revealed;
    const key = $("plot-key");
    key.replaceChildren();
    const series = candidates.map((p,k) => {
      const values = actual ? state.outcome?.outcomes?.find(r=>r.symbol===p.symbol)?.actual_pct :
        mode === "price" ? p.price_volume_forecast_pct : p.forecast_pct;
      const entry = el("div","key-stock");
      const label = el("span","",p.name);
      label.append(el("small","",p.symbol));
      entry.append(label,el("strong","",pct(values?.[4])));
      key.append(entry);
      return {name:p.name,values:[0,...Array.from({length:5},(_,i)=>values?.[i] ?? null)]};
    });
    const title = actual ? "实际累计涨跌" : mode === "price" ? "仅量价预测" : "量价与图谱预测";
    $("plot-note").textContent = state.outcomeError || (state.outcomeLoading ? "读取归档行情…" : title + " · 相对研究日收盘");
    plot(host,{labels:["收盘","T+1","T+2","T+3","T+4","T+5"],series,title,unit:"%",format:pct,dark:true});
    tabs.forEach(t => {
      t.setAttribute("aria-pressed",String(t.dataset.compare===mode));
      t.disabled = t.dataset.compare==="actual" ? !state.forecast.outcome_available || state.outcomeLoading :
        t.dataset.compare==="price" && !candidates.some(p=>p.price_volume_forecast_pct?.some(Number.isFinite));
      if (t.dataset.compare==="actual") t.textContent = state.revealed ? "实际走势" : "揭晓实际";
    });
  }
  document.addEventListener("fin:case", ({detail:{state,info}}) => {
    const changed = previousDay !== state.caseKey;
    if (changed || (!state.revealed && mode === "actual")) mode = "graph";
    previousDay = state.caseKey;
    $("folio-case").value = previousDay;
    for (const button of document.querySelectorAll("[data-case]")) {
      button.setAttribute("aria-pressed", String(button.dataset.case === previousDay));
    }
    if (changed && !$("chat-empty").hidden && !$("chat-question").value && !$("chat-as-of").disabled) {
      $("chat-as-of").value = previousDay;
      $("chat-as-of").dispatchEvent(new Event("change"));
    }
    const candidates = info.symbols.map(symbol=>state.forecast?.predictions?.find(r=>r.symbol===symbol));
    if (state.loading || state.error || !candidates.every(c=>Array.isArray(c?.forecast_pct))) {
      latest = null;
      $("plot-key").replaceChildren();
      $("source-path").replaceChildren();
      tabs.forEach(t=>{ t.disabled=true; });
      const message = state.loading ? "正在读取归档案例…" : "归档未能读取。";
      host.textContent = message;
      host.removeAttribute("role");
      host.removeAttribute("tabindex");
      $("plot-note").textContent = "相对研究日收盘 · 累计涨跌";
      $("archive-brief").textContent = message;
      if (!state.loading) {
        const retry = el("button","retry-read","重新读取");
        retry.type="button"; retry.onclick=()=> $("case-select").dispatchEvent(new Event("change"));
        host.append(retry);
      }
      return;
    }
    const first = !latest;
    latest = {state,info,candidates};
    if (first) {
      showSummary(state,info,candidates);
      renderPath(state,info,candidates);
    }
    draw();
  });
  for (const button of document.querySelectorAll("[data-case]")) {
    button.onclick = () => {
      $("folio-case").value = button.dataset.case;
      $("folio-case").dispatchEvent(new Event("change"));
    };
  }
  $("folio-case").onchange = event => {
    const control = $("case-select");
    control.value = event.target.value;
    control.dispatchEvent(new Event("change"));
  };
  tabs.forEach(t=>t.onclick = async () => {
    if (!latest) return;
    const request = latest.state.requestId;
    if (t.dataset.compare === "actual" && !latest.state.revealed) {
      const reveal = $("reveal");
      const onResult = () => {
        if (latest && latest.state.requestId === request && latest.state.outcomeLoading) return;
        document.removeEventListener("fin:case",onResult);
        if (latest && latest.state.requestId === request && latest.state.revealed) {
          mode = "actual"; draw();
        }
      };
      if (reveal.disabled) return;
      document.addEventListener("fin:case",onResult);
      reveal.click();
    } else {
      mode = t.dataset.compare;
      draw();
    }
  });
  if ("ResizeObserver" in window) new ResizeObserver(draw).observe(host);
  else window.addEventListener("resize",draw);
})();
