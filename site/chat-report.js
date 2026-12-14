(() => {
  "use strict";
  const {el,pct}=window.FinView;
  const dialog=document.getElementById("research-summary-dialog");
  const textarea=document.getElementById("research-summary-text");
  document.getElementById("close-research-summary").onclick=()=>dialog.close();

  function findings(view,tools,focusChart) {
    // Older saved turns could retain every attempt. Both the card and the
    // exported report must describe the final call, including a failed retry.
    const available=new Set();
    for (const tool of tools) {
      if (tool?.ok===true) available.add(tool.name);
      else available.delete(tool?.name);
    }
    const latest=[...view.artifacts].reverse();
    const tables=latest.filter(item=>item.type==="table");
    const table=(...keys)=>tables.find(item=>keys.every(key=>item.columns.some(column=>column.key===key)));
    const cards=[];
    if (available.has("screen_forecast")) {
      const ranking=table("rank","baseline_rank","graph_5d_pct","price_volume_5d_pct");
      const lead=ranking?.rows.find(row=>row.rank===1 && Number.isFinite(row.graph_5d_pct));
      if (lead) cards.push(["第五日 · 图谱与量价第 1",lead.name+" "+pct(lead.graph_5d_pct),
        "仅量价 "+pct(lead.price_volume_5d_pct)+" · 第 "+lead.baseline_rank+" 名"]);
    }
    if ((available.has("compare_forecast") || available.has("five_day_forecast")) && !focusChart) {
      const comparison=table("name","graph_5d_pct","price_volume_5d_pct","delta");
      const rows=comparison?.rows.filter(row=>Number.isFinite(row.delta)) || [];
      const lead=rows.reduce((best,row)=>!best || Math.abs(row.delta)>Math.abs(best.delta)?row:best,undefined);
      if (lead) cards.push(["第五日 · 两种模型的最大差值",lead.name,
        "图谱与量价减去仅量价："+(lead.delta>0?"+":"")+lead.delta.toFixed(2)+" 个百分点"]);
    }
    if (available.has("live_forecast") && !focusChart) {
      const chart=latest.find(item=>item.type==="line" && item.title==="按需计算 · 五日累计预测");
      for (const series of chart?.series.filter(item=>item.name.endsWith(" · 收盘价＋图谱")).slice(0,2) || []) {
        const issuer=series.name.replace(/ · 收盘价＋图谱$/,"");
        const baseline=chart.series.find(item=>item.name===issuer+" · 仅收盘价");
        const value=series.values.at(-1), comparison=baseline?.values.at(-1);
        if (!Number.isFinite(value)) continue;
        cards.push(["第五日 · 收盘价＋图谱",issuer+" "+pct(value),
          Number.isFinite(comparison)?"仅收盘价 "+pct(comparison):"按需计算"]);
      }
    }
    if (available.has("live_backtest")) {
      const chart=latest.find(item=>item.type==="line" && item.title==="按需回测 · 累计净收益");
      for (const series of chart?.series || []) {
        const value=series.values.at(-1);
        if (Number.isFinite(value)) cards.push(["截至 "+chart.labels.at(-1)+" · 累计净收益",pct(value),series.name]);
      }
    }
    if (available.has("peer_financials")) {
      const report=table("parent_margin_pct","revenue","profit");
      if (report) {
        const comparable=report.rows.filter(row=>Number.isFinite(row.parent_margin_pct));
        cards.push(["同报告期 · 合并报表",comparable.length+" 家有可比净利率",
          report.rows.length-comparable.length+" 家缺本期可比财务"]);
        if (comparable.length===1) cards.push(["归母净利率",comparable[0].name+" "+pct(comparable[0].parent_margin_pct),
          "归母净利润 ÷ 营业收入"]);
      }
    }
    if (available.has("backtest")) {
      const backtest=table("window","label","net_return_pct","max_drawdown_pct");
      for (const row of backtest?.rows || []) {
        if (row.label!=="量价 + 细分同业图谱" || !Number.isFinite(row.net_return_pct)) continue;
        const base=backtest.rows.find(item=>item.window===row.window && item.label==="仅量价");
        const delta=base && Number.isFinite(base.net_return_pct) ? row.net_return_pct-base.net_return_pct : null;
        const comparison=delta==null ? "" :
          " · "+(delta===0 ? "与仅量价持平" : (delta>0?"领先":"落后")+"仅量价 "+Math.abs(delta).toFixed(2)+" 个百分点");
        cards.push([String(row.window).slice(0,4)+" · 图谱组扣费净收益",pct(row.net_return_pct),
          "最大回撤 "+pct(row.max_drawdown_pct)+comparison]);
      }
    }
    return cards;
  }

  function highlights(view,tools,focusChart) {
    const cards=findings(view,tools,focusChart);
    if (!cards.length) return null;
    const panel=el("section","result-cards");
    panel.setAttribute("aria-label","关键结果");
    for (const [label,value,detail] of cards) {
      const card=el("div","result-card");
      card.append(el("span","",label),el("strong","",value),el("small","",detail));
      panel.append(card);
    }
    return panel;
  }

  function splitWarnings(warnings) {
    const gaps=[], notes=[];
    const dateGap=warning=>/^研究日无(?:原模型)?预测/.test(warning);
    for (const warning of warnings) {
      const missing=dateGap(warning) || /^(固定样本内暂无该业务|未找到该业务的可见证据|未查到该研究日的有效披露|缺少指定期间可用的财务指标|缺少当日预测|因缺少完整预测|研究日及之前尚无完整回测窗口|本机尚未建立|研究日与指定证券|可见公告中未找到)/.test(warning);
      (missing?gaps:notes).push(warning);
    }
    return {gaps,notes,missingForecastDate:gaps.some(dateGap)};
  }

  const text=value=>String(value??"—").trim().replace(/\s+/g," ").replace(/[\\|`*_\[\]<>]/g,"\\$&");
  function tableMarkdown(table,forReport=false) {
    const cell=(value,column)=>Number.isFinite(value) && ["%","百分点","pp"].includes(column.unit)
      ? value.toFixed(2) : text(value);
    const row=items=>"| "+items.join(" | ")+" |";
    const labels=table.columns.map(c=>text(c.label)+(c.unit?"（"+text(c.unit)+"）":""));
    const rows=table.rows.slice(0,10).map(entry=>table.columns.map(c=>cell(entry[c.key],c)));
    // A4 pages cannot scroll. Keep wide rows readable in both preview and export.
    const wide=forReport && (labels.length>8 || rows.some(cells=>cells.some(v=>v.length>70)));
    const body=wide
      ? rows.map(cells=>"- "+cells.map((v,i)=>labels[i]+"："+v).join("；"))
      : [row(labels),row(labels.map(()=> "---")),...rows.map(row)];
    return [
      (forReport?"#### ":"### ")+text(table.title),"",
      ...(table.source ? [text(table.source),""] : []),
      ...body,
      ...(table.rows.length>10 ? ["","其余记录见底稿。"] : []),"",
    ];
  }
  function summary(view,question,answer,partial) {
    const lines=["## 研究摘要","","- 研究日："+view.day,"- 问题："+text(question),""];
    if (partial) lines.push("模型回答中断。以下为已完成的查证。","");
    if (answer) lines.push(text(answer.slice(0,900)),"");
    const tables=view.artifacts.filter(item=>item.type==="table");
    for (const table of tables.slice(0,2)) lines.push(...tableMarkdown(table));
    if (tables.length>2) lines.push("其余表格见底稿。","");
    if (view.warnings.length) lines.push("### 缺项与口径","",...view.warnings.map(w=>"- "+text(w)),"");
    if (view.entries.length) {
      lines.push("### 原文依据","");
      for (const source of view.entries.slice(0,12)) {
        const company=source.symbol?source.symbol+" · ":"";
        const page=Number.isInteger(source.page)&&source.page>0?" · 第 "+source.page+" 页":"";
        lines.push("- ["+text(company+source.title+page)+"](<"+source.url+">) · "+source.date);
      }
      if (view.entries.length>12) lines.push("- 其余来源见底稿。");
    }
    return lines.join("\n").trim()+"\n";
  }
  async function copy(view,question,answer,partial,control) {
    const report=summary(view,question,answer,partial);
    try {
      await navigator.clipboard.writeText(report);
      control.textContent="摘要已复制";
      setTimeout(()=>control.textContent="复制研究摘要",1800);
    } catch {
      if (!control.isConnected || dialog.open) return;
      textarea.value=report;
      dialog.showModal();
      textarea.focus();
      textarea.select();
    }
  }

  function sessionMarkdown(session) {
    const rounds=session.turns.map(({req,payload})=>({
      req,payload,view:window.FinResults.snapshot(payload,session.day),
    }));
    const lines=["# 研究会话报告","",text(session.title),"","- 研究日："+session.day,
      "- 已保存轮次："+rounds.length];
    const started=new Date(session.startedAt);
    if (Number.isFinite(session.startedAt) && Number.isFinite(started.getTime()))
      lines.push("- 会话发起："+started.toLocaleString("zh-CN",{hour12:false}));
    lines.push("");
    const points=new Set(), limits=new Set(), sources=new Map();
    const sections=[];
    rounds.forEach(({req,payload,view},index)=>{
      findings(view,Array.isArray(payload.tools)?payload.tools:[]).forEach(([label,value,detail])=>{
        points.add(text("第 "+(index+1)+" 轮 · "+label+"："+value+"。"+detail));
      });
      view.warnings.forEach(note=>limits.add(text(note)));
      const citations=new Set();
      for (const source of view.entries) {
        if (!sources.has(source.url)) sources.set(source.url,{source,number:sources.size+1});
        citations.add(sources.get(source.url).number);
      }
      sections.push("### 第 "+(index+1)+" 轮 · "+(req.inspect?"本地查证":"对话"),"",text(req.label),"");
      if (typeof payload.answer==="string") {
        const rendered=window.FinResults.prose(payload.answer);
        const paragraphs=[...rendered.querySelectorAll("p")].slice(0,2).map(node=>node.textContent).join(" ");
        const excerpt=(paragraphs || rendered.textContent).trim().slice(0,500);
        if (excerpt) sections.push("回答摘录："+text(excerpt),"");
      }
      const tables=view.artifacts.filter(item=>item.type==="table");
      tables.slice(0,2).forEach(item=>sections.push(...tableMarkdown(item,true)));
      if (tables.length>2) sections.push("其余表格可在本轮底稿复核。","");
      if (citations.size) sections.push("出处："+Array.from(citations,n=>"#"+n).join("、"),"");
    });
    if (points.size) lines.push("## 关键发现","",...Array.from(points,point=>"- "+point),"");
    lines.push("## 分轮查证","",...sections);
    if (limits.size) lines.push("## 数据缺项与口径","",...Array.from(limits,note=>"- "+note),"");
    if (sources.size) {
      lines.push("## 财报与公告出处","");
      for (const {source,number} of sources.values()) {
        const page=Number.isInteger(source.page)&&source.page>0?" · 第 "+source.page+" 页":"";
        const label=[source.symbol,source.title+page].filter(Boolean).join(" · ");
        lines.push(number+". ["+text(label)+"](<"+source.url+">) · "+source.date);
      }
    }
    return lines.join("\n").trim()+"\n";
  }

  function openSession(session) {
    const report=document.getElementById("session-report-dialog");
    const body=document.getElementById("session-report-body");
    const markdown=sessionMarkdown(session);
    body.replaceChildren(window.FinResults.prose(markdown));
    body.scrollTop=0;
    const button=document.getElementById("export-session-report");
    const status=document.getElementById("session-report-status");
    status.textContent="";
    button.onclick=()=>downloadSession(body,session.day,button,status);
    report.showModal();
  }

  async function downloadSession(body,day,button,status) {
    button.disabled=true;
    status.textContent="正在生成 PDF…";
    try {
      const response=await fetch("/api/research/report.pdf",{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({day,html:body.firstElementChild.innerHTML}),
      });
      if (!response.ok) {
        const error=await response.json().catch(()=>null);
        throw Error(typeof error?.detail==="string"?error.detail:"无法生成 PDF。");
      }
      const file=await response.blob();
      if (file.type!=="application/pdf") throw Error("服务没有返回 PDF 文件。");
      const url=URL.createObjectURL(file);
      const link=el("a");
      link.href=url;
      link.download="研究会话报告-"+day+".pdf";
      body.append(link);
      link.click();
      link.remove();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      status.textContent="PDF 下载已开始。";
    } catch (error) {
      status.textContent=error.message || "无法生成 PDF，请重试。";
    } finally {
      button.disabled=false;
    }
  }

  document.getElementById("close-session-report").onclick=()=>document.getElementById("session-report-dialog").close();
  window.FinChatReport=Object.freeze({highlights,splitWarnings,copy,openSession});
})();
