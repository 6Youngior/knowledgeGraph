(() => {
  "use strict";
  const id = (name) => document.getElementById(name);
  const form = id("chat-form");
  if (!form) return;
  const status = id("chat-status"), date = id("chat-as-of"), question = id("chat-question");
  const send = id("chat-send"), clear = id("chat-clear"), log = id("chat-transcript");
  const empty = id("chat-empty"), feedback = id("chat-feedback");
  const prompts = [...document.querySelectorAll("[data-chat-question]")];
  const toolLabels = {
    historical_peer_review: "历史同业", historical_peer_financial_review: "同业财务",
    five_day_forecast: "五日预测", course_backtest: "扣费回测", course_evidence: "课程对照",
    peer_evidence: "历史同业", compare_forecast: "预测与量价基线", filing_metrics: "财务指标",
    peer_financials: "同业财务", backtest: "扣费回测", benchmark: "课程对照",
  };
  let enabled = false, busy = false, history = [], researchDay = date.value;

  function buttons() {
    send.disabled = !enabled || busy || !date.value || !question.value.trim();
    question.disabled = busy;
    date.disabled = busy;
    clear.disabled = busy;
    prompts.forEach((button) => { button.disabled = busy; });
  }

  function reset() {
    history = [];
    log.replaceChildren();
    empty.hidden = false;
    researchDay = date.value;
    feedback.textContent = "";
    buttons();
  }

  function row(role, text, payload = {}) {
    const block = document.createElement("article");
    block.className = "research-turn " + role;
    const label = document.createElement("h3");
    label.textContent = role === "user" ? "你的问题" : "FinGragh Agent";
    const body = document.createElement("p");
    body.className = "research-answer";
    body.textContent = text;
    block.append(label, body);
    const toolNames = [...new Set((Array.isArray(payload.tools) ? payload.tools : [])
      .map((tool) => tool?.name)
      .filter((name) => typeof name === "string" && /^[a-z_]{2,64}$/.test(name)))];
    if (toolNames.length) {
      const tools = document.createElement("p");
      tools.className = "research-tools";
      tools.textContent = "本轮调用：" + toolNames.map((name) => toolLabels[name] || name).join(" · ");
      block.append(tools);
    }
    if (Array.isArray(payload.evidence) && payload.evidence.length) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "财报出处";
      details.append(summary);
      const sources = document.createElement("ul");
      const seen = new Set();
      for (const item of payload.evidence) {
        let url;
        try { url = new URL(item?.url); } catch { continue; }
        if (url.protocol !== "https:" || url.hostname !== "static.cninfo.com.cn" ||
          !Number.isInteger(item.page) || item.page < 1 ||
          typeof item.available_at !== "string" || item.available_at > researchDay) continue;
        url.hash = "page=" + item.page;
        if (seen.has(url.href)) continue;
        seen.add(url.href);
        const source = document.createElement("li"), link = document.createElement("a");
        link.href = url.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = `${item.symbol ? item.symbol + " · " : ""}${item.title || "财报"} · 第 ${item.page} 页 · ${item.available_at} ↗`;
        source.append(link);
        if (typeof item.quote === "string" && item.quote.trim()) {
          const excerpt = document.createElement("p");
          excerpt.className = "research-source-quote";
          excerpt.textContent = item.quote.replace(/\s+/g, " ").trim();
          source.append(excerpt);
        }
        sources.append(source);
      }
      if (seen.size) {
        details.append(sources);
        block.append(details);
      }
    }
    empty.hidden = true;
    log.append(block);
    id("chat-viewport").scrollTop = id("chat-viewport").scrollHeight;
    return block;
  }

  async function check() {
    try {
      const response = await fetch("/api/research/chat/status", { cache: "no-store" });
      if (!response.ok) throw Error();
      const config = await response.json();
      enabled = config.available === true;
      status.textContent = enabled ? "对话已配置" : "仅归档回放可用";
      status.dataset.mode = enabled ? "live" : "archive";
      if (!enabled) {
        feedback.textContent = "当前不调用模型。选择上方问题，直接查看归档依据。";
        status.title = config.reason || "";
      }
    } catch {
      status.textContent = "对话服务未连接";
      feedback.textContent = "可先用下方离线回放。";
    }
    buttons();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!enabled || busy || !form.reportValidity()) return;
    if (date.value !== researchDay) reset();
    const text = question.value.trim();
    if (!text) return;
    const user = { role: "user", content: text };
    // Keep recent complete turns only. The server owns tool permissions and date limits.
    const recent = history.slice(-8);
    while (recent.reduce((length, item) => length + item.content.length, text.length) > 15000) {
      recent.splice(0, 2);
    }
    const messages = [...recent, user];
    const pending = row("user", text);
    busy = true;
    feedback.textContent = "正在研究，Agent 会按问题选择工具…";
    question.value = "";
    buttons();
    try {
      const response = await fetch("/api/research/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ as_of: researchDay, messages }),
        signal: AbortSignal.timeout(180000),
      });
      const payload = await response.json();
      if (!response.ok || typeof payload.answer !== "string" || !payload.answer.trim()) {
        throw Error(typeof payload.detail === "string" ? payload.detail : "未收到答案，请重试。");
      }
      history = [...messages, { role: "assistant", content: payload.answer.slice(0, 4000) }];
      row("assistant", payload.answer, payload);
      feedback.textContent = "可以按同一个研究日继续追问。";
    } catch (error) {
      pending.remove();
      empty.hidden = Boolean(history.length);
      question.value = text;
      feedback.textContent = error.name === "TimeoutError" ? "本轮超时，问题已保留。" :
        "本轮未完成，问题已保留。" + (error.message || "");
    } finally {
      busy = false;
      buttons();
    }
  });
  question.addEventListener("input", buttons);
  date.addEventListener("change", () => {
    const hadHistory = history.length > 0;
    reset();
    if (hadHistory) feedback.textContent = "已切换研究日，开始新对话，避免混入别的日期的证据。";
  });
  clear.addEventListener("click", () => { reset(); question.value = ""; buttons(); question.focus(); });
  prompts.forEach((button) => button.addEventListener("click", () => {
    if (!enabled) {
      const target = { "2026-08-24":"cutoff-title", "2026-11-12":"backtest-title" }[button.dataset.chatDate];
      if (!target) id("folio-case").value = button.dataset.chatDate;
      if (!target) id("folio-case").dispatchEvent(new Event("change"));
      id(target || "dossier").scrollIntoView({ block:"center" });
      return;
    }
    const prior = date.value;
    date.value = button.dataset.chatDate;
    if (date.value !== prior) reset();
    question.value = button.dataset.chatQuestion;
    buttons();
    question.focus();
  }));
  check();
})();
