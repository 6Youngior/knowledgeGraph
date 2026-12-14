// Optional one-shot search. Deliberately no connection to the research transcript.
(() => {
  "use strict";
  const trigger = document.getElementById("chat-today");
  const dialog = document.getElementById("today-search");
  if (!trigger || !dialog) return;
  const make = (tag, text) => {
    const e = document.createElement(tag);
    if (text) e.textContent = text;
    return e;
  };
  let day = "", active;
  const head = make("div");
  head.className = "settings-head";
  const close = make("button", "关闭");
  close.type = "button";
  head.append(make("h2", "查最新"), close);
  const dateNote = make("p");
  const form = make("form");
  const label = make("label", "公开检索词");
  const query = make("input");
  query.id = "today-query";
  query.required = true;
  query.type = "text";
  query.autocomplete = "off";
  query.maxLength = 83;
  query.placeholder = "寒武纪 最新 公告";
  label.htmlFor = query.id;
  const preview = make("p");
  preview.id = "today-preview";
  const send = make("button", "确认发给 Bing");
  send.id = "today-send";
  send.type = "submit";
  const status = make("p");
  status.id = "today-status";
  status.setAttribute("role", "status");
  const results = make("div");
  results.id = "today-results";
  form.append(label, query, preview, send);
  dialog.append(head, dateNote, form, status, results);
  function update() {
    query.disabled = Boolean(active);
    send.disabled = !day || Boolean(active) || !query.value.trim();
    preview.textContent = query.value.trim() ? "本次发送：「" + query.value.trim() + "」" :
      "输入公司简称、代码或业务名，可加“最新 公告”等，最多四个词。";
  }
  function reset() {
    active?.abort();
    active = undefined;
    query.value = "";
    results.replaceChildren();
    status.textContent = "";
    update();
  }
  function clear() {
    if (dialog.open) dialog.close();
    reset();
  }
  close.onclick = clear;
  dialog.addEventListener("close", () => { if (!dialog.open) reset(); });
  trigger.onclick = () => {
    if (!day || dialog.open) return;
    reset();
    dateNote.textContent = "北京时间 " + day + " · 独立查证，关键词将发送给默认模型和 Bing。搜索摘要不会进入研究对话、预测或回测。";
    dialog.showModal();
    query.focus();
  };
  query.oninput = () => {
    results.replaceChildren();
    status.textContent = "";
    update();
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const words = query.value.trim();
    if (!day || !words || active || !dialog.open) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 170000);
    active = ctrl;
    update();
    status.textContent = "正在查找公开线索…";
    results.replaceChildren();
    try {
      const response = await fetch("/api/research/pi-chat/today", {
        method: "POST", headers: {"Content-Type": "application/json"}, signal: ctrl.signal,
        body: JSON.stringify({as_of: day, query: words, approved: true})
      });
      const data = await response.json();
      if (active !== ctrl || !dialog.open) return;
      if (!response.ok) {
        status.textContent = typeof data?.detail === "string" ? data.detail : "检索未完成，请核对关键词。";
        return;
      }
      if (data?.mode !== "today" || data.as_of !== day || data.query !== words ||
          !Array.isArray(data.results) || typeof data.answer !== "string") throw Error();
      const list = make("ol");
      for (const item of data.results.slice(0, 5)) {
        const url = new URL(item.url);
        if (url.protocol !== "https:" || url.username || url.password) throw Error();
        const link = make("a", item.title);
        link.href = url.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        const li = make("li");
        const time = make("time", item.retrieved_at.slice(11, 16) + " 检索");
        time.dateTime = item.retrieved_at;
        const source = make("p", url.hostname + " · ");
        source.append(time);
        li.append(link, make("p", item.snippet), source);
        list.append(li);
      }
      status.textContent = "未核验的搜索摘要 · 检索时间不等于发布时间";
      results.append(make("p", data.answer), list);
    } catch {
      if (active === ctrl) status.textContent = "未收到可用结果，请检查本机服务。";
    } finally {
      clearTimeout(timer);
      if (active === ctrl) { active = undefined; update(); }
    }
  };
  window.FinToday = {
    clear,
    configure(config) {
      const next = config?.enabled === true && /^\d{4}-\d\d-\d\d$/.test(config.today) ? config.today : "";
      if (day !== next) clear();
      day = next;
      trigger.hidden = !day;
    }
  };
})();
