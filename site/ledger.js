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
  // Dates belong to this retrospective panel only, never the research conversation.
  const eventSources = [
    ["发布","https://api-docs.deepseek.com/news/news250120/","模型发布"],
    ["适配报道","https://www.ithome.com/0/828/487.htm","产品适配"],
    ["公司产品","https://static.cninfo.com.cn/finalpage/2026-08-14/1225472510.PDF#page=14","中报第 14 页"],
    ["证券代码","https://www.sse.com.cn/disclosure/announcement/listing/ipo/c/c_20220811_86447590.shtml","上市公告"]
  ];
  function eventCase(data, asOf) {
    if (data?.as_of !== asOf) throw Error();
    if (data.found === false) return ["截至这一天，档案还不能把模型、产品和上市公司连起来。",
      el("p","event-missing","缺少可核对的正文，暂不列出公司。没有足够的证据，不等于没有发生适配。")];
    const {rows,available_at:available} = data;
    if (data.found !== true || data.model!=="DeepSeek-R1" || !Array.isArray(rows) ||
        rows.length!==eventSources.length || !window.FinView.iso(available) || available>asOf ||
        !rows.some(row=>row?.available_at===available)) throw Error();
    const list=el("div","event-sources");
    rows.forEach((row,i)=>{
      const [relation,url,label]=eventSources[i];
      if (row?.relation!==relation || row.url!==url ||
          !window.FinView.iso(row.published_at) || !window.FinView.iso(row.available_at) ||
          row.published_at>row.available_at || row.available_at>available ||
          typeof row.quote!=="string" || !row.quote.trim() || typeof row.publisher!=="string") throw Error();
      const detail=el("details");
      const summary=el("summary");
      summary.append(el("span","",label),el("time","",row.published_at),el("span","",row.publisher));
      const link=el("a","","查看原文 ↗");
      link.href=url; link.target="_blank"; link.rel="noopener noreferrer";
      const meta=el("p","","本地可查日 "+row.available_at+" · ");
      meta.append(link);
      detail.append(summary,el("blockquote","",row.quote),meta);
      list.append(detail);
    });
    list.append(el("p","figure-note","适配来自报道，中报只核实产品归属。适配不代表拿到订单，也不能据此预测收益。"));
    return [data.model+" 于 "+rows[0].published_at+" 发布。本地从 "+available+" 起能核实完整关系："+data.product+" 属于"+data.name+"（"+data.symbol+"）。",list];
  }
  const requests = new Map();
  async function review(id, tool, asOf, render, args={}) {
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
        body:JSON.stringify({tool,as_of:asOf,arguments:args})
      });
      if (!response.ok) throw Error();
      const payload = await response.json();
      if (payload.as_of !== asOf) throw Error();
      const [message, output] = render(payload.data,asOf);
      if (requests.get(id) !== controller) return;
      status.textContent = message;
      host.replaceChildren(output);
    } catch {
      if (requests.get(id) !== controller) return;
      status.textContent = "此日期的归档暂时无法核对。";
      const retry = el("button","","重新读取");
      retry.type = "button";
      retry.onclick = () => review(id,tool,asOf,render,args);
      host.replaceChildren(retry);
    } finally { clearTimeout(timeout); }
  }
  const date = node("shadow-date");
  date.onchange = () => review("shadow","shadow_review",date.value,shadow);
  date.onchange();
  review("rag","benchmark","2026-11-12",rag);
  const eventDate=node("event-date");
  eventDate.onchange=()=>review("event","event_path",eventDate.value,eventCase,{model:"DeepSeek-R1"});
  eventDate.onchange();
})();
