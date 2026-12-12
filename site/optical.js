/* Keep historical outcomes out of the initial read and each new case. */
(() => {
  "use strict";
  const {el, iso, pct} = window.FinView;
  const byId = name => document.getElementById("optical-" + name);
  const picker = byId("event"), notice = byId("notice"), study = byId("study"), retry = byId("retry");
  const reveal = byId("reveal"), outcome = byId("outcome");
  const roles = {module:"光模块整件", assembly:"整件代工", component:"光器件", chip:"光芯片",
                 research:"研发线索", unknown:"未核实"};
  const note = text => el("p", "opt-note", text);
  const endpoint = "/api/optical-events";
  let pending;

  // Replacing a controller invalidates late responses, even after an A → B → A switch.
  async function read(path, render, onError) {
    pending?.abort();
    const request = pending = new AbortController();
    const timer = setTimeout(() => request.abort(), 15000);
    try {
      const response = await fetch(endpoint + path, {signal:request.signal, cache:"no-store"});
      if (!response.ok) throw Error();
      const result = await response.json();
      if (pending === request) render(result);
    } catch {
      if (pending === request) onError();
    } finally {
      clearTimeout(timer);
    }
  }

  function citation(label, raw, filing = false, page) {
    let url;
    const fallback = el("span", "", label + "（链接未核验）");
    try { url = new URL(raw); } catch { return fallback; }
    if (url.protocol !== "https:" || url.username || url.password ||
        url.host !== (filing ? "static.cninfo.com.cn" : "www.globenewswire.com") ||
        !(filing ? /^\/finalpage\/.+\.pdf$/i : /^\/news-release\//).test(url.pathname)) return fallback;
    url.hash = filing && Number.isInteger(page) && page > 0 ? "page=" + page : "";
    const link = el("a", "", label + " ↗");
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  }

  function filing(row, day) {
    const item = el("details"), summary = el("summary", "", row.company);
    const records = row.evidence;
    if (!records.every(e => iso(e.available_at) && e.available_at <= day && e.quote)) throw Error();
    summary.append(el("small", "", row.symbol), el("b", "", records.length ? roles[row.role] : roles.unknown));
    item.append(summary);
    if (!records.length) item.append(note("截至当日没有可核实这项业务的财报原文。"));
    for (const ev of records) {
      const quote = el("blockquote", "", ev.quote);
      const src = el("small", "", ev.available_at + " 披露 · ");
      const page = Number.isInteger(ev.page) && ev.page > 0 ? " 第 " + ev.page + " 页" : "";
      src.append(citation((ev.title || "财报原文") + page, ev.source_url, true, ev.page));
      quote.append(src);
      item.append(quote);
    }
    return item;
  }

  function matches(selection, companies) {
    const box = byId("pairs");
    const names = new Map(companies.map(r => [r.symbol, r.company]));
    const pairs = selection.pairs;
    if (!pairs.length) {
      box.replaceChildren(note("截至当日，业务证据和事前行情不足以组成一对。"));
      return;
    }
    const cell = (symbol, value) => {
      const entry = el("div", "", (names.get(symbol) || symbol) + " ");
      entry.append(el("span", "", pct(value)));
      return entry;
    };
    const heading = el("div", "opt-pair");
    heading.append(el("div", "", "光模块整件厂"), el("div", "", "其他环节对照"));
    box.replaceChildren(heading);
    for (const p of pairs) {
      const line = el("div", "opt-pair");
      line.append(cell(p.symbol, p.momentum_pct), cell(p.peer, p.peer_momentum_pct));
      box.append(line);
    }
    const distinct = new Set(pairs.map(p => p.peer)).size;
    const gap = Math.max(...pairs.map(p => Math.abs(p.momentum_pct - p.peer_momentum_pct)));
    box.append(note(`每家整件厂匹配涨跌幅最接近的代工、器件或芯片公司。共 ${pairs.length} 对，涉及 ${distinct} 家对照公司，允许重复匹配。配对内涨跌幅最多相差 ${gap.toFixed(2)} 个百分点。`));
  }

  function returns(r, day) {
    const reasons = {
      unmatched:"未形成配对，没有可比收益。",
      insufficient_window:"归档行情还未覆盖完整五日窗口，暂不计算收益。",
      missing_quotes:"部分配对缺少收盘价，不剔除、不补零，暂不计算组间差。"
    };
    if (Object.hasOwn(reasons, r.status)) return [note(reasons[r.status])];
    if (r.status !== "complete" || !(r.valid_pairs > 0) || !iso(r.entry_date) || !iso(r.exit_date) ||
        r.entry_date <= day || r.exit_date <= r.entry_date ||
        ![r.module_pct, r.peer_pct, r.gap_pp, r.module_net_pct, r.peer_net_pct, r.net_gap_pp].every(Number.isFinite))
      throw Error();
    const limit = Math.max(Math.abs(r.module_net_pct), Math.abs(r.peer_net_pct)) || 1;
    function bar(label, value) {
      const row = el("div", value > 0 ? "opt-bar opt-gain" : "opt-bar", label), track = el("span"), fill = el("i");
      const width = 50 * Math.abs(value) / limit;
      fill.style.width = width + "%";
      fill.style.left = (value < 0 ? 50 - width : 50) + "%";
      track.setAttribute("aria-hidden", "true");
      track.append(fill);
      row.append(track, el("strong", "", pct(value)));
      return row;
    }
    const pp = n => pct(n).replace("%", " 个百分点");
    return [
      note(`${r.entry_date} 至 ${r.exit_date} · ${r.valid_pairs} 对 · 等权净收益`),
      bar("整件厂", r.module_net_pct), bar("对照组", r.peer_net_pct),
      el("strong", "", "整件厂 − 对照组：" + pp(r.net_gap_pp)),
      note(`买入和卖出各按 0.1% 计费。扣费前两组分别为 ${pct(r.module_pct)}、${pct(r.peer_pct)}，相差 ${pp(r.gap_pp)}。组间差不是做空组合的收益。`)
    ];
  }

  function robustness(result) {
    if (!result || result.status !== "complete") return [];
    const {matched, supported, equal_gap_pp:equal, single_gap_low_pp:lo,
           single_gap_high_pp:hi, supported_gap_pp:blend} = result;
    if (!Number.isInteger(matched) || !Number.isInteger(supported) || matched < 1 || supported < 0 ||
        supported > matched || ![equal,lo,hi].every(Number.isFinite) || lo > hi ||
        (supported ? !Number.isFinite(blend) : blend !== null)) throw Error();
    const pp = n => pct(n).replace("%", " 个百分点");
    const row = (name, value) => {
      const item = el("div", "opt-pair");
      item.append(el("div", "", name), el("div", "", value));
      return item;
    };
    const detail = el("details", "opt-robustness");
    detail.append(el("summary", "", "换个对照，结论一样吗？"),
      note("以下均为整件厂减对照的扣费收益差。单一对照逐家计算，不代表可事前挑出最好的一个。"),
      row("其他环节公司等权", pp(equal)),
      row("逐家只用一个对照", pp(lo) + " 至 " + pp(hi)),
      row("只比事前走势可匹配的子样本", supported ? pp(blend) : "无可比样本"),
      note(`有 ${matched} 家整件厂，其中 ${supported} 家的事前 20 日涨幅落在可用对照范围内。子样本按事前涨幅匹配，不能代表全组。`));
    return [detail];
  }

  function resetOutcome() {
    outcome.replaceChildren();
    reveal.setAttribute("aria-expanded", "false");
    reveal.textContent = "揭晓五日表现";
    reveal.disabled = false;
  }

  function toggle(selection) {
    if (reveal.getAttribute("aria-expanded") === "true") return resetOutcome();
    reveal.disabled = true;
    outcome.textContent = "正在读取独立结算记录…";
    read("/" + selection.event_id + "/outcome", result => {
      const same = result.selection;
      if (same.event_id !== selection.event_id || same.prior_session !== selection.prior_session ||
          same.event_date !== selection.event_date || JSON.stringify(same.pairs) !== JSON.stringify(selection.pairs))
        throw Error();
      outcome.replaceChildren(...returns(result.replay, selection.event_date), ...robustness(result.sensitivity));
      reveal.textContent = "收起五日表现";
      reveal.setAttribute("aria-expanded", "true");
      reveal.disabled = false;
    }, () => {
      outcome.textContent = "本次结算未能核实，请重试。";
      reveal.textContent = "重新读取五日表现";
      reveal.disabled = false;
    });
  }

  function fail(reload) {
    notice.textContent = "暂时无法核实这期公告和事前资料。";
    retry.hidden = false;
    retry.onclick = reload;
  }

  function choose() {
    const id = picker.value;
    study.hidden = retry.hidden = true;
    notice.textContent = "正在核对事前披露…";
    resetOutcome();
    reveal.onclick = null;
    read("/" + id, data => {
      const {event, prior_session:day, companies, selection} = data;
      if (event.event_id !== id || !iso(day) || !iso(event.event_date) || day >= event.event_date ||
          selection.event_id !== id || selection.event_date !== event.event_date || selection.prior_session !== day)
        throw Error();
      const published = new Date(event.published_at).toLocaleTimeString("zh-CN", {
        timeZone:"Asia/Shanghai", hour:"2-digit", minute:"2-digit", hourCycle:"h23"
      });
      byId("source").replaceChildren(event.event_date + " " + published + " 北京时间 · ",
        citation(event.title, event.source_url));
      if (event.summary) byId("source").append("　" + event.summary);
      byId("cutoff").textContent = `截至 ${day} · ${companies.length} 家中 ${data.coverage.known} 家可分组`;
      const files = companies.map(row => filing(row, day));
      const first = companies.findIndex(row => row.role === "module" && row.evidence.length);
      if (first >= 0) files[first].open = true;
      byId("files").replaceChildren(...files);
      matches(selection, companies);
      const limits = byId("limits");
      const notes = [data.limitations, selection.limitations].flat().filter(s => typeof s === "string");
      limits.querySelector("div").replaceChildren(...notes.map(note));
      limits.open = false;
      limits.hidden = !notes.length;
      reveal.onclick = () => toggle(selection);
      notice.textContent = "";
      study.hidden = false;
    }, () => fail(choose));
  }

  function load() {
    retry.hidden = true;
    read("", ({events}) => {
      const available = events.filter(e => /^[a-z0-9][a-z0-9_-]{0,79}$/.test(e.event_id) && iso(e.event_date));
      if (!available.length) {
        notice.textContent = "当前研究日还没有可查的公告。";
        return;
      }
      picker.replaceChildren(...available.map(e => new Option(e.event_date, e.event_id)));
      if (available.some(e => e.event_id === "cohr-2026q4")) picker.value = "cohr-2026q4";
      picker.disabled = false;
      picker.onchange = choose;
      choose();
    }, () => fail(load));
  }
  load();
})();
