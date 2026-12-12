/* Independent archival checks. Never send these results to the dated conversation. */
(() => {
  "use strict";
  const { el, pct } = window.FinView;
  const node = id => document.getElementById(id);
  function table(title, headings, rows) {
    const result = el("table");
    result.append(el("caption", "sr-only", title));
    const head = result.createTHead().insertRow();
    headings.forEach(label => {
      const field = el("th", "", label);
      field.scope = "col";
      head.append(field);
    });
    const body = result.createTBody();
    rows.forEach(([name, ...fields]) => {
      const tr = body.insertRow();
      const rowTitle = el("th", "", name);
      rowTitle.scope = "row";
      tr.append(rowTitle);
      fields.forEach(value => tr.append(el("td", "", value)));
    });
    return result;
  }
  function rag({audit}) {
    const {summary, tasks, expected_count} = audit;
    const rows = [["首次图谱", summary.graph], ["RAG 原答卷", summary.rag], ["原答卷 + 图谱", summary.union]];
    if (audit.kind !== "retrospective_frozen_answer_union" || !Number.isInteger(tasks) ||
        !Number.isInteger(expected_count) || rows.some(([,row]) =>
          !Number.isInteger(row?.complete) || !Number.isInteger(row?.verified_correct))) throw Error();
    return [
      "RAG 答对 "+summary.rag.complete+" 题，补入图谱后答对 "+summary.union.complete+" 题。图谱单独使用时答对 "+summary.graph.complete+" 题。",
      table("固定答卷补漏复核", ["答题方式", "整题正确", "入选且核验通过"],
        rows.map(([name,r]) => [name, r.complete+" / "+tasks, r.verified_correct+" / "+expected_count]))
    ];
  }
  function shadow({summary:s}) {
    if (!Number.isInteger(s?.scored) || !Number.isInteger(s.pending)) throw Error();
    const status = s.scored+" 期已结算，"+s.pending+" 期待结算。";
    if (!s.scored) return [status, el("p","","第一期还没到卖出日，暂无收益可比较。")];
    const rows = [["图谱 + 收盘价", s.with_graph], ["仅收盘价", s.price_only], ["同池等权", s.equal_weight]];
    if (!Number.isInteger(s.graph_ahead_of_price) || rows.some(([,r]) =>
        !Number.isFinite(r?.mean_independent_return_pct) || !Number.isInteger(r.positive_windows))) throw Error();
    return [
      status+"其中图谱组合有 "+s.graph_ahead_of_price+" 期跑赢仅用收盘价的组合。",
      table("独立影子实验", ["组合", "平均净收益", "盈利期数"],
        rows.map(([name,r]) => [name, pct(r.mean_independent_return_pct), r.positive_windows+" / "+s.scored]))
    ];
  }
  const requests = new Map();
  async function review(id, tool, asOf, render) {
    requests.get(id)?.abort();
    const controller = new AbortController();
    requests.set(id,controller);
    const timeout = setTimeout(()=>controller.abort(), 30000);
    const status = node(id+"-proof"), host = node(id+"-data");
    status.textContent = "正在核对归档…";
    host.replaceChildren();
    try {
      const response = await fetch("/api/research/chat/inspect", {
        method:"POST", headers:{"Content-Type":"application/json"}, signal:controller.signal,
        body:JSON.stringify({tool,as_of:asOf,arguments:{}})
      });
      if (!response.ok) throw Error();
      const payload = await response.json();
      if (payload.as_of !== asOf) throw Error();
      const [message, output] = render(payload.data);
      if (requests.get(id) !== controller) return;
      status.textContent = message;
      host.replaceChildren(output);
    } catch {
      if (requests.get(id) !== controller) return;
      status.textContent = "此日期的归档暂时无法核对。";
      const retry = el("button","","重新读取");
      retry.type = "button";
      retry.onclick = () => review(id,tool,asOf,render);
      host.replaceChildren(retry);
    } finally { clearTimeout(timeout); }
  }
  const date = node("shadow-date");
  date.onchange = () => review("shadow","shadow_review",date.value,shadow);
  date.onchange();
  review("rag","benchmark","2026-11-12",rag);
})();
