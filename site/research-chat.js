(() => {
  "use strict";
  const { el, iso, pct } = window.FinView;
  const { prose, open, clear, snapshot, button } = window.FinResults;
  const id = name => document.getElementById(name);
  const form=id("chat-form"), day=id("chat-as-of"), status=id("chat-status"), question=id("chat-question");
  const transcript=id("chat-transcript"), viewport=id("chat-viewport"), empty=id("chat-empty");
  const submit=id("chat-send"), stop=id("chat-stop"), toggle=id("change-mode"), feedback=id("chat-feedback");
  const choice=id("tool-choice"), edit=id("edit-args"), dialog=id("tool-options");
  const prompts=[...document.querySelectorAll("[data-chat-question]")];
  const workspace=id("workspace"), compactFolio=window.matchMedia("(max-width:1050px)");
  const presetMode=id("preset-mode");
  // In chat mode these fill an editable prompt; they never send a model request on click.
  const examples=[
    {date:"2026-10-12", label:"寒武纪未来五天会涨吗？",
      question:"寒武纪未来五天会涨吗？请画出未来五个交易日的预测曲线，与只看量价的结果对照，并说明预测有哪些不确定性。"},
    {date:"2026-08-24", label:"哪些公司在做光模块？",
      question:"样本里哪些公司已经披露了光模块业务？请列出同行和财报页码，区分整件产品、整件代工和只提供零部件的公司。没有证据的地方留空。"}
  ];
  // The first two model examples differ from the offline shortcuts. Match verbatim only:
  // never infer a company, date or business from free text or a follow-up.
  const localExamples=[
    {label:"本地查寒武纪五日曲线",tool:"compare_forecast",args:{stocks:["688256.SH"],include_path:true}},
    {label:"本地查光模块同行与出处",tool:"peer_evidence",args:{business:"光模块"}},
    {label:"本地查扣费回测",tool:"backtest",args:{}},
    {label:"本地查芯片同行排名",tool:"screen_forecast",args:{business:"AI 加速芯片"}}
  ];
  function rescue(req) {
    const as_of=req.body.as_of;
    const index=prompts.findIndex((item,i)=>
      (examples[i]?.question ?? item.dataset.chatQuestion)===req.label &&
      (examples[i]?.date ?? item.dataset.chatDate)===as_of);
    const local=localExamples[index];
    if (!local) return;
    return button("local-rescue",local.label,()=>run({
      inspect:true,sideLookup:true,label:local.label+" · "+as_of,
      body:{as_of,tool:local.tool,arguments:local.args}
    }));
  }
  const original = prompts.map(b=>b.lastChild.textContent);
  const toolNames = Object.fromEntries([...choice.options].map(opt=>[opt.value,opt.textContent]));
  const lookup = name => Object.hasOwn(toolNames,name) ? toolNames[name] : "研究工具";
  const stockTools=["business_graph","compare_forecast","market_history","filing_metrics","filing_trend","shadow_signal"];
  const noArgs=["benchmark","backtest","research_scope","shadow_review","event_path"];
  let currentDay=day.value, companies=[], businesses=[], selected=[], history=[], context, running;
  let business="", industryQuery="", period="", days=20, daily=false, live=false, ready=false, offline=true;
  let disclosureArgs=null;
  const disclosureInput=()=>{
    const symbol=id("disclosure-symbol").value.trim().toUpperCase();
    const query=id("disclosure-query").value.trim();
    const document=id("disclosure-document").value.trim();
    return /^(?:6[0-9]{5}\.SH|[03][0-9]{5}\.SZ)$/.test(symbol) && query &&
      (!document || /^[0-9]{10}\.pdf$/i.test(document)) ?
      {symbol,query,...(document ? {document} : {})} : null;
  };
  const names=stocks=>stocks.map(symbol=>companies.find(c=>c.symbol===symbol)?.name || symbol).join("、");
  let workingSelection=[], lastCaseRequest;
  const limitFor=tool=>tool==="filing_trend"?3:6;
  const usePeriod=tool=>["filing_trend","peer_financials"].includes(tool);
  const uiDate=()=>day.value && iso(day.value) && day.validity.valid;
  function optionsLabel() {
    const tool=choice.value;
    if (noArgs.includes(tool)) return "按研究日筛选";
    if (tool==="industry_evidence") return industryQuery || "输入公司或产品";
    if (tool==="search_disclosure_pages") return disclosureArgs ? disclosureArgs.symbol+" · "+disclosureArgs.query : "输入证券代码与关键词";
    if (["peer_evidence","screen_forecast"].includes(tool)) return business || "选择业务";
    if (tool==="peer_financials") return [business,period].filter(Boolean).join(" · ") || "选择报告期";
    if (tool==="filing_trend") return [names(selected)||"选择公司",period].filter(Boolean).join(" · ");
    if (tool==="compare_forecast" && daily) return (names(selected)||"选择公司")+" · 逐日";
    return (names(selected)||"选择公司") + (tool==="market_history" ? " · "+days+" 日" : "");
  }
  function sync() {
    const working=Boolean(running), tool=choice.value;
    day.disabled=working;
    id("chat-clear").disabled=working;
    submit.disabled=working || !ready || !uiDate() || (!offline && (!live || !question.value.trim()));
    question.disabled=working || offline;
    id("model-compose").hidden=offline;
    id("inspect-compose").hidden=!offline;
    stop.hidden=!working;
    submit.hidden=working;
    submit.textContent=offline ? "查证 ↑" : "发送问题 ↑";
    status.textContent=!ready ? "检查连接…" : offline ? "离线查证" : "模型对话";
    status.dataset.mode=offline ? "archive" : "live";
    toggle.hidden=!live;
    toggle.disabled=working;
    toggle.textContent=offline?"切回对话":"直接查证";
    if (presetMode) presetMode.textContent=!ready ? "研究示例" : offline ? "本地归档示例 · 不调用模型" : "问题示例 · 选中后可编辑";
    transcript.querySelectorAll(".compare-leaders,.local-rescue,.retry-request").forEach(b=>b.disabled=working);
    choice.disabled=working;
    edit.disabled=working;
    edit.hidden=!offline || noArgs.includes(tool);
    edit.textContent=optionsLabel() + " ▾";
    edit.title=optionsLabel();
    id("args-note").hidden=!noArgs.includes(tool);
    prompts.forEach((b,i)=>{
      b.disabled=!ready||working;
      const label=!offline && examples[i] ? examples[i].label : original[i];
      if (b.lastChild.textContent!==label) b.lastChild.textContent=label;
      if (workspace) {
        const date=!offline && examples[i] ? examples[i].date : b.dataset.chatDate;
        b.dataset.presetDay=date;
        b.title="切换到 "+date+" · "+(offline ? "直接查证" : "填入问题");
      }
    });
    document.querySelectorAll("[data-case],#folio-case,#case-select").forEach(b=>b.disabled=working);
    id("jump-compose").textContent=offline?"查证 ↓":"提问 ↓";
  }
  function hint() {
    feedback.textContent = "";
  }
  function reset() {
    currentDay=day.value;
    history=[]; context=undefined;
    empty.hidden=false;
    transcript.replaceChildren();
    clear();
    hint(); sync();
  }
  function focusInput() {
    const control=offline ? choice : question;
    control.focus({preventScroll:true});
    form.scrollIntoView({block:"nearest"});
  }
  const mobile=()=>window.matchMedia("(max-width:960px)").matches;
  document.addEventListener("fin:case",({detail:{state,info}})=>{
    // Repainting a chart should not overwrite a manual company choice.
    if (state.loading || state.error || !info || state.requestId===lastCaseRequest) return;
    lastCaseRequest=state.requestId;
    if (empty.hidden || question.value || running) return;
    selected=info.symbols.slice();
    business=info.product;
    sync();
  });
  function showStocks() {
    const search=id("stock-filter").value.toLowerCase().trim();
    const field=id("stock-options"), limit=limitFor(choice.value);
    field.replaceChildren();
    const refresh=()=>{
      id("selected-stock-names").textContent = "已选 "+workingSelection.length+" / "+limit+"　"+names(workingSelection);
      id("apply-settings").disabled = !workingSelection.length || workingSelection.length>limit ||
        (usePeriod(choice.value) && !id("tool-period").value);
      field.querySelectorAll("input").forEach(input=>input.disabled=!input.checked && workingSelection.length>=limit);
    };
    companies.filter(c=>(c.name+c.symbol).toLowerCase().includes(search)).forEach(c=>{
      const label=el("label");
      const box=el("input");
      box.type="checkbox"; box.value=c.symbol; box.checked=workingSelection.includes(c.symbol);
      box.onchange=()=>{
        if (box.checked && !workingSelection.includes(c.symbol)) workingSelection.push(c.symbol);
        if (!box.checked) workingSelection=workingSelection.filter(x=>x!==c.symbol);
        refresh();
      };
      label.append(box,el("span","",c.name),el("small","",c.symbol)); field.append(label);
    });
    if (!field.childElementCount) field.append(el("p","","未找到匹配的样本公司。"));
    refresh();
  }
  function periods() {
    if (!uiDate()) return [];
    const year=Number(day.value.slice(0,4)), values=[];
    for(let y=year;y>=Math.max(year-5,2021);y--) {
      for(const month of ["12-31","06-30"]) if (y+"-"+month<=day.value) values.push(y+"-"+month);
    }
    return values;
  }
  function configure() {
    const tool=choice.value;
    const wantStocks=stockTools.includes(tool), wantSector=["peer_evidence","peer_financials","screen_forecast"].includes(tool);
    if ((wantStocks && !companies.length) || (wantSector && !businesses.length)) {
      feedback.textContent="未读取到公司目录，请重新载入页面或更换查证工具。";
      return;
    }
    id("tool-query-title").textContent=lookup(tool);
    const wantIndustry=tool==="industry_evidence", wantDisclosure=tool==="search_disclosure_pages";
    id("tool-hint").textContent=day.value+" · "+(wantDisclosure ? "只检索研究日可见的精选公告。关键词可用空格分隔；同一份公告可限定 PDF 文件名。" : wantIndustry ? "按名称或代码查阅原始披露，区分发布、上架和业务披露。" : wantStocks ? "选 1 至 "+limitFor(tool)+" 家公司。研究日之后的披露不参与查证。" :
      tool==="screen_forecast" ? "从已披露这项业务且两种模型都有预测的公司中，取图谱与量价模型的前三名。" : "按当天已披露的信息确定同行，未披露的财务指标留空。");
    id("industry-field").hidden=!wantIndustry;
    id("industry-query").value=industryQuery;
    for (const key of ["symbol","query","document"]) {
      id("disclosure-"+key+"-field").hidden=!wantDisclosure;
      id("disclosure-"+key).value=disclosureArgs?.[key] || "";
    }
    id("lookback-field").hidden=tool!=="market_history";
    id("path-field").hidden=tool!=="compare_forecast";
    id("tool-path").value=daily?"daily":"end";
    id("tool-days").disabled=tool!=="market_history"; id("tool-days").value=days;
    id("stocks-field").hidden=id("empty-stocks").hidden=!wantStocks;
    id("business-field").hidden=!wantSector;
    id("period-field").hidden=!usePeriod(tool);
    if (usePeriod(tool)) id("tool-period").replaceChildren(...periods().map(p=>new Option(p,p,false,p===period)));
    id("stock-filter").value="";
    if (wantStocks) {
      workingSelection=selected.slice(); showStocks();
    } else {
      id("tool-business").replaceChildren(...businesses.map(b=>new Option(b,b,false,b===business)));
      id("apply-settings").disabled=wantDisclosure ? !disclosureInput() : wantIndustry ? !industryQuery : tool==="peer_financials" && !id("tool-period").value;
    }
    dialog.showModal();
  }
  edit.onclick=configure;
  id("industry-query").oninput=()=>{ id("apply-settings").disabled=!id("industry-query").value.trim(); };
  for (const key of ["symbol","query","document"])
    id("disclosure-"+key).oninput=()=>{ id("apply-settings").disabled=!disclosureInput(); };
  id("empty-stocks").onclick=()=>{ workingSelection=[]; showStocks(); };
  id("stock-filter").oninput=showStocks;
  id("dismiss-options").onclick=()=>dialog.close();
  id("tool-settings").onsubmit=event=>{
    event.preventDefault();
    if (stockTools.includes(choice.value)) {
      if (!workingSelection.length || workingSelection.length>limitFor(choice.value)) return;
      selected=workingSelection.slice();
    } else if (choice.value==="search_disclosure_pages") {
      const args=disclosureInput();
      if (!args) return;
      disclosureArgs=args;
    } else if (choice.value==="industry_evidence") {
      industryQuery=id("industry-query").value.trim();
    } else business=id("tool-business").value;
    if (usePeriod(choice.value)) period=id("tool-period").value;
    if (choice.value==="market_history") days=Number(id("tool-days").value);
    if (choice.value==="compare_forecast") daily=id("tool-path").value==="daily";
    dialog.close(); sync(); submit.focus();
  };
  function argumentsFor(tool) {
    if (tool==="event_path") return {model:"DeepSeek-R1"};
    if (tool==="industry_evidence") return industryQuery ? {query:industryQuery} : null;
    if (tool==="search_disclosure_pages") return disclosureArgs;
    if (stockTools.includes(tool)) {
      if (!selected.length || selected.length>limitFor(tool)) return null;
      if (tool==="filing_trend") return period && period<=day.value ? {stocks:selected,period_end:period} : null;
      if (tool==="compare_forecast" && daily) return {stocks:selected,include_path:true};
      return tool==="market_history" ? {stocks:selected,lookback:days} : {stocks:selected};
    }
    if (["peer_evidence","screen_forecast"].includes(tool)) return business ? {business} : null;
    if (tool==="peer_financials") return business && period && period<=day.value ? {business,period_end:period,stocks:[]} : null;
    return {};
  }
  function moveTo(row) {
    requestAnimationFrame(()=>{
      if (!row.isConnected) return;
      const space=viewport.scrollHeight-viewport.clientHeight;
      const paired=workspace && row.classList.contains("assistant") &&
        row.previousElementSibling?.classList.contains("user") &&
        row.offsetHeight+row.previousElementSibling.offsetHeight+32<=viewport.clientHeight;
      const first=paired ? row.previousElementSibling : row;
      // Keep the beginning of the exchange in view when the entire thread almost fits.
      viewport.scrollTop=workspace && space<10 ? 0 :
        viewport.scrollTop+first.getBoundingClientRect().top-viewport.getBoundingClientRect().top;
      if (mobile()) viewport.scrollIntoView({block:"nearest"});
    });
  }
  function focusTurn(row) {
    const heading=row.querySelector("h3");
    heading.tabIndex=-1;
    heading.focus({preventScroll:true});
  }
  function displayLabel(req) {
    if (!workspace || !req.inspect) return req.label;
    // The date is already visible in the tool trail and folio header.
    for (const sep of ["\n"," · "]) {
      const suffix=sep+req.body.as_of;
      if (req.label.endsWith(suffix)) return req.label.slice(0,-suffix.length);
    }
    return req.label;
  }
  function turn(role,title,content) {
    const node=el("article","research-turn "+role);
    node.append(el("h3","",title),content);
    empty.hidden=true;
    transcript.append(node);
    return node;
  }
  function overview(payload,view,tool) {
    const data=payload.data;
    if (tool==="industry_evidence") {
      if (data?.status==="archive_unavailable") return "本地没有安装产业关系归档。";
      return data?.status==="matched" ? "找到 "+data.total+" 条研究日已公开的关系，显示 "+data.rows.length+" 条。" :
        "截至研究日，归档中没有命中的关系。未查到不代表不存在。";
    }
    if (tool==="search_disclosure_pages") {
      if (data?.status==="matched") return "在 "+data.visible_documents+" 份可见公告中找到 "+data.rows.length+" 个原文页。";
      return {archive_unavailable:"本机未安装公告全文索引。",no_visible_documents:"该证券或指定公告在研究日内暂无可查归档。",
        not_found:"可见的公告内未找到匹配片段。"}[data?.status] || "暂无补查结果。";
    }
    if (tool==="event_path") return data?.found===true && Array.isArray(data.rows) && data.rows.length===4 ?
      "DeepSeek-R1 于 "+data.rows[0].published_at+" 发布。本地档案从 "+data.available_at+" 起能核实 "+data.product+" 的适配报道和产品归属。技术适配不能证明订单或股价受益。" :
      "截至研究日，现有档案不足以核实完整的适配关系。";
    if (tool==="business_graph" && Array.isArray(data?.common_business) && data.common_business.length &&
        data.common_business.every(x=>typeof x==="string")) return "共同披露的业务："+data.common_business.join("、")+"。";
    if (["compare_forecast","shadow_signal","screen_forecast"].includes(tool) && Array.isArray(data?.rows)) {
      if (tool==="compare_forecast" && data.rows.length) {
        const pairs=data.rows.filter(r=>typeof r?.name==="string").map(r=>
          r.name+"：图谱与量价 "+pct(r.graph_5d_pct)+"，仅量价 "+pct(r.price_volume_5d_pct));
        if (pairs.length) return "归档模拟 · 第五日累计预测（非涨跌概率）\n"+pairs.join("\n");
      }
      const parts=data.rows.filter(r=>Number.isFinite(r?.graph_5d_pct)&&typeof r.name==="string")
        .map(r=>r.name+" "+pct(r.graph_5d_pct));
      if (tool==="screen_forecast" && parts.length) return data.business+" · 第五日累计预测从高到低："+parts.join("、")+"。";
      if (parts.length) return (tool==="shadow_signal" ? "独立影子预测（非原 Alpha158）：" : "图谱与量价模型的第五日累计预测：")+parts.join("、")+"。";
    }
    if (tool==="backtest" && Array.isArray(data?.closed_windows)) {
      const parts=data.closed_windows.map(w=>{
        const row=w?.rows?.find(r=>r?.id==="with_graph");
        return row ? w.year+" 年模拟区间："+pct(row.net_return_pct)+"，最大回撤 "+pct(row.max_drawdown_pct) : "";
      }).filter(Boolean);
      if (parts.length) return "图谱组合扣费后表现\n"+parts.join("\n");
    }
    const graph=view.artifacts.find(x=>x.type==="graph");
    if (graph) return "查到 "+graph.nodes.filter(n=>n.kind==="company").length+" 家公司、"+graph.edges.length+" 条业务关系。";
    if (view.artifacts.length) return view.artifacts.map(x=>x.title).join("；")+"。";
    return view.entries.length ? "找到 "+view.entries.length+" 条原文。" : "这个研究日没有匹配的查证结果。";
  }
  function compareLeaders(payload,asOf,sideLookup) {
    const {data,research_context:ctx}=payload;
    if (payload.as_of!==asOf || data?.as_of!==asOf || ctx?.as_of!==asOf ||
        !data.forecast_available || !Array.isArray(data.rows) || data.rows.length<2 || !Array.isArray(ctx.stocks)) return;
    const pair=data.rows.slice(0,2);
    if (!pair.every((r,i)=>Number.isFinite(r?.graph_5d_pct) && Number.isFinite(r.price_volume_5d_pct) &&
        r.symbol===ctx.stocks[i] && companies.some(c=>c.symbol===r.symbol && c.name===r.name)) ||
        pair[0].symbol===pair[1].symbol || pair[0].rank!==1 || pair[0].graph_5d_pct<pair[1].graph_5d_pct ||
        pair[1].rank!==(pair[0].graph_5d_pct===pair[1].graph_5d_pct?1:2)) return;
    // Keep the displayed order, including ties. Do not change the user's tool settings or draft.
    const stocks=pair.map(r=>r.symbol);
    return button("compare-leaders",workspace?"对比前两家曲线":"本地对比前两家五日曲线",()=>run({
      inspect:true,sideLookup,focusChart:true,label:"本地五日预测对比 · "+names(stocks)+" · "+asOf,
      body:{as_of:asOf,tool:"compare_forecast",arguments:{stocks,include_path:true}}
    }));
  }
  function focusFolio() {
    const folio=id("tool-folio");
    folio.querySelector(".folio-scroll")?.focus({preventScroll:true});
    folio.scrollIntoView({block:"nearest"});
  }
  // These are typed offline tool records, never numbers inferred from model prose.
  function archiveSummary(payload,view,req) {
    const tool=req.body.tool;
    const fallback=()=>el("p","research-answer",overview(payload,view,tool));
    const ranked=tool==="screen_forecast";
    const data=payload.data, rows=data?.rows;
    if (!workspace || (!ranked && tool!=="compare_forecast") || payload.as_of!==view.day ||
        data?.as_of!==view.day || !Array.isArray(rows) || !rows.length || rows.length>6 ||
        !rows.every(r=>typeof r?.name==="string" && Number.isFinite(r.graph_5d_pct) &&
          Number.isFinite(r.price_volume_5d_pct) && (!ranked || Number.isInteger(r.rank)))) return fallback();
    // The explicit "compare leaders" action already has a ranking above it.
    // Reference the returned spread instead of repeating all of the same numbers.
    if (req.focusChart && rows.length===2 && view.artifacts.some(a=>a.type==="line")) {
      const table=view.artifacts.find(a=>a.type==="table" && a.rows.length===2 &&
        a.rows.every((r,i)=>r.name===rows[i].name && Number.isFinite(r.delta)));
      if (table) {
        const report=el("p","research-answer");
        report.append("第五日，加入图谱后的预测与仅量价预测相比，");
        table.rows.forEach((r,i)=>{
          const delta=Math.abs(r.delta).toFixed(2);
          const change=delta==="0.00" ? "差值约为 0" : (r.delta>0?"高 ":"低 ")+delta;
          report.append(r.name,el("strong","",change+" 个百分点"),i ? "。" : "，");
        });
        return report;
      }
    }
    const result=el("table","forecast-readout");
    const title=ranked ? data.business+" · 第五日累计预测" : "第五日累计预测";
    result.createCaption().textContent=title;
    const head=result.createTHead().insertRow();
    for (const label of [ranked ? "排名 / 公司" : "公司","图谱与量价","仅量价"]) {
      const header=el("th","",label); header.scope="col"; head.append(header);
    }
    const body=result.createTBody();
    for (const r of rows) {
      const tr=body.insertRow(), name=el("th");
      name.scope="row";
      if (ranked) name.append(el("span","",String(r.rank).padStart(2,"0")));
      name.append(r.name);
      tr.append(name,el("td","",pct(r.graph_5d_pct)),el("td","",pct(r.price_volume_5d_pct)));
    }
    const out=el("div","local-forecast");
    out.append(result,el("p","origin-note","归档模拟 · 数值为累计收益率预测，并非上涨概率。"));
    return out;
  }
  function render(payload,req,partial=false) {
    const view=snapshot(payload,req.body.as_of);
    const title=partial?"已查证部分 · 模型中断":req.inspect?"离线查证":"FinGraghAgent";
    const content=partial?el("p","research-answer","模型没有完成回答。下列数据来自已成功的工具。"):
      req.inspect?archiveSummary(payload,view,req):prose(payload.answer);
    const row=turn("assistant",title,content);
    if (workspace && req.inspect) row.classList.add("archive-response");
    const tools=Array.isArray(payload.tools)?payload.tools.slice(0,24):[];
    // Lead with the chart when a single screening tool produced both views.
    if (tools.length===1 && tools[0]?.name==="screen_forecast" && view.artifacts.length===2 &&
        view.artifacts[0].type==="table" && view.artifacts[1].type==="bar") view.artifacts.reverse();
    if (tools.length) {
      const trace=el("details","research-tools");
      const succeeded=tools.filter(t=>t?.ok===true).length;
      trace.append(el("summary","","工具调用 "+succeeded+"/"+tools.length+" 成功 · "+req.body.as_of));
      const steps=el("ol");
      tools.forEach(t=>steps.append(el("li","",lookup(t?.name)+(t?.ok===true?" · 成功":" · 未完成"))));
      trace.append(steps);
      row.append(trace);
    }
    view.warnings.forEach(text=>row.append(el("p","turn-warning",text)));
    const actions=el("div","turn-actions");
    if (view.entries.length || view.artifacts.length) {
      const show=trigger=>open(view,displayLabel(req),partial,trigger);
      const buttonTitle=workspace ? "查看底稿 · "+view.artifacts.length+" 图 / "+view.entries.length+" 条原文" :
        "查看底稿 · "+view.artifacts.length+" 图表 / "+view.entries.length+" 条原文";
      const openButton=button("open-results",buttonTitle,()=>{
        show(openButton);
        focusFolio();
      });
      if (req.inspect && !partial && req.body.tool==="screen_forecast") {
        const compare=compareLeaders(payload,req.body.as_of,req.sideLookup);
        if (compare) actions.append(compare);
      }
      actions.append(openButton);
      if (!workspace || !compactFolio.matches || req.focusChart) show(openButton);
    } else clear();
    if (!partial && !req.inspect) {
      const copy=button("copy-turn","复制回答",async()=>{
        try {
          await navigator.clipboard.writeText(payload.answer);
          copy.textContent="已复制";
          setTimeout(()=>copy.textContent="复制回答",1800);
        } catch { feedback.textContent="浏览器未允许复制。可选中回答后手动复制。"; }
      });
      actions.append(copy);
    }
    row.append(actions);
    moveTo(row);
    if (req.focusChart && view.artifacts.length) requestAnimationFrame(()=>{ if (row.isConnected && !id("tool-folio").hidden) focusFolio(); });
    return row;
  }
  function modelRequest(text) {
    const recent=history.slice(-8);
    while (recent.length && recent.reduce((sum,item)=>sum+item.content.length,text.length)>15500) recent.splice(0,2);
    const messages=[...recent,{role:"user",content:text}];
    const body={as_of:day.value,messages};
    if (context?.as_of===day.value) body.research_context=context;
    return {inspect:false,body,label:text};
  }
  async function run(req) {
    if (running || req.body.as_of!==day.value) return;
    const controller=new AbortController();
    const started=Date.now();
    running=controller;
    // The launcher is hidden or disabled during a request. Keep the keyboard
    // cursor in this turn, but don't pull it back if the reader moves elsewhere.
    const launcher=document.activeElement;
    const follow=form.contains(launcher) || empty.contains(launcher) ||
      (transcript.contains(launcher) && launcher.matches("button"));
    let result;
    const user=turn("user",req.inspect?"本地查询":"你的问题",el("p","research-answer",displayLabel(req)));
    if (workspace && req.inspect) user.classList.add("archive-query");
    const working=el("p","pending-note",req.inspect?"正在读取本地归档…":"正在研究…");
    user.append(working);
    moveTo(user);
    if (follow) focusTurn(user);
    if (!req.inspect) question.value="";
    feedback.textContent=req.inspect ? "只查询研究日可见的本地记录。" : "停止等待不会撤销已发送的请求。";
    sync();
    const interval=setInterval(()=>{
      const elapsed=Math.floor((Date.now()-started)/1000);
      working.textContent=(req.inspect?"正在读取归档":"等待模型与工具返回")+" · "+elapsed+" 秒";
    },1000);
    const timer=setTimeout(()=>controller.abort("timeout"),req.inspect?45000:180000);
    try {
      const response=await fetch("/api/research/chat"+(req.inspect?"/inspect":""),{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(req.body),signal:controller.signal,
      });
      const data=await response.json().catch(()=>null);
      if (controller.signal.aborted) throw Error();
      if (!response.ok) {
        if (!req.inspect && data?.partial?.as_of===req.body.as_of) render(data.partial,req,true);
        const detail=typeof data?.detail==="string"?data.detail.slice(0,520):"研究请求未完成（"+response.status+"）。";
        throw new Error(detail,{cause:"display"});
      }
      if (!data || (data.as_of!=null && data.as_of!==req.body.as_of) ||
          (!req.inspect && (typeof data.answer!=="string" || !data.answer.trim()))) {
        throw new Error("未收到当前研究日的有效结果。",{cause:"display"});
      }
      result=render(data,req);
      if (!req.inspect) {
        history=[...req.body.messages,{role:"assistant",content:data.answer.slice(0,5900)}];
      }
      // A side lookup must not change which companies a pending question refers to.
      if (!req.sideLookup && (!req.inspect || !question.value.trim()) && data.research_context?.as_of===req.body.as_of) {
        context=data.research_context;
      }
      feedback.textContent=workspace && offline && req.inspect ? "" : req.sideLookup && !offline ? "已读取本地档案，未调用模型。对话仍保留原上下文。" :
        req.inspect ? "查证完成。可切换工具或修改研究对象。" : "按相同研究日追问。切换日期会清空当前对话。";
    } catch (error) {
      if (!req.inspect) question.value=req.label;
      const warning=controller.signal.aborted ? (controller.signal.reason==="timeout"?"请求等待超时。":"已停止等待。") :
        error.cause==="display" ? error.message : "未能读取研究结果，请检查服务是否连接。";
      const row=turn("failure","本轮未完成",el("p","turn-warning",warning));
      const retry=button("retry-request",req.inspect?"再次查证":"重试原问题",()=>{
        if (running) return;
        // Never resubmit a stale multi-turn conversation or silently overwrite a draft.
        if (!req.inspect) {
          if (question.value.trim()!==req.label || offline) { feedback.textContent="已保留当前草稿。请切回模型对话并确认要发送的内容。"; return; }
          form.requestSubmit();
        } else run(req);
      });
      const local=!req.inspect && rescue(req);
      if (local) {
        const actions=el("div","turn-actions");
        actions.append(local,retry); row.append(actions);
      } else row.append(retry);
      result=row;
      moveTo(row);
      feedback.textContent=req.inspect?"可调整参数后再查证。":"问题已保留，未写入模型对话历史。";
    } finally {
      clearInterval(interval); clearTimeout(timer); working.remove();
      const stillHere=user.contains(document.activeElement) || document.activeElement===stop;
      running=undefined; sync();
      if (stillHere && result) focusTurn(result);
    }
  }
  form.onsubmit=event=>{
    event.preventDefault();
    if (running || !ready || !uiDate()) return;
    if (currentDay!==day.value) reset();
    if (offline) {
      const args=argumentsFor(choice.value);
      if (!args) { configure(); return; }
      run({inspect:true,body:{as_of:day.value,tool:choice.value,arguments:args},
        label:lookup(choice.value)+" · "+optionsLabel()+"\n"+day.value});
    } else if (live && question.value.trim()) run(modelRequest(question.value.trim()));
  };
  stop.onclick=()=>running?.abort("cancel");
  id("chat-clear").onclick=()=>{ question.value=""; reset(); focusInput(); };
  day.addEventListener("change",()=>{
    if (!uiDate()) { sync(); return; }
    if (period>day.value) period="";
    const hadTurns=transcript.childElementCount>0;
    if (currentDay!==day.value) {
      reset();
      if (hadTurns) feedback.textContent="研究日已切换，对话与上一轮底稿已清空。";
    }
    sync();
  });
  day.oninput=sync;
  choice.onchange=()=>{
    if (usePeriod(choice.value) && !period) period=periods()[0] || "";
    sync();
    feedback.textContent=choice.value.startsWith("shadow_")
      ? "独立影子实验，非原 Alpha158。请将研究日设在 2026-11-13 至 12-11，预测只支持交易日。" : "";
  };
  question.oninput=sync;
  question.onkeydown=e=>{
    if (e.key!=="Enter" || e.shiftKey || e.isComposing || e.keyCode===229) return;
    e.preventDefault();
    if (!submit.disabled) form.requestSubmit();
  };
  toggle.onclick=()=>{ offline=!offline; hint(); sync(); focusInput(); };
  id("jump-compose").onclick=focusInput;
  prompts.forEach((b,index)=>b.onclick=()=>{
    if (!offline && question.value.trim() && !prompts.some((item,i)=>
      (examples[i]?.question ?? item.dataset.chatQuestion)===question.value)) {
      feedback.textContent="输入框中有未发送的草稿。先发送或清空，再切换问题。";
      focusInput(); return;
    }
    const example=offline ? null : examples[index];
    day.value=example?.date ?? b.dataset.chatDate;
    day.dispatchEvent(new Event("change"));
    if (!offline) {
      question.value=example?.question ?? b.dataset.chatQuestion;
      sync(); focusInput();
      return;
    }
    choice.value=["compare_forecast","peer_financials","backtest","screen_forecast"][index];
    if (index===0) selected=["300499.SZ","603019.SH"];
    if (index===1) { business="光模块"; period="2026-06-30"; }
    if (index===3) business="AI 加速芯片";
    sync(); form.requestSubmit();
  });
  document.querySelectorAll("[data-case]").forEach(b=>b.addEventListener("click",()=>{
    if (empty.hidden && !running) {
      day.value=b.dataset.case; reset();
      const close=id("tool-folio"); if (!close.hidden) clear();
    }
  }));
  async function read(url) {
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),12000);
    try {
      const response=await fetch(url,{cache:"no-store",signal:controller.signal});
      return response.ok ? await response.json() : {};
    } catch { return {}; }
    finally { clearTimeout(timer); }
  }
  async function check() {
    sync();
    const [config,options]=await Promise.all([read("/api/research/chat/status"),read("/api/stocks/peers/options")]);
    live=config?.available===true;
    const directory=Array.isArray(config?.universe)&&config.universe.length?config.universe:options?.companies;
    companies=Array.isArray(directory)?directory.filter(c=>typeof c?.name==="string" && typeof c.symbol==="string"):[];
    businesses=Array.isArray(options?.categories)?options.categories.map(c=>c?.label).filter(s=>typeof s==="string"):[];
    ready=true; offline=!live;
    if (typeof config?.reason==="string") status.title=config.reason;
    hint(); sync();
  }
  check();
})();
