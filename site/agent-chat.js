// Pi owns the conversation. This page keeps only an opaque, in-memory session handle.
(() => {
  "use strict";
  const { el, iso }=window.FinView;
  const { button, clear, open, inlineAnswer, snapshot }=window.FinResults;
  const endpoint="/api/research/pi-chat";
  const id=name=>document.getElementById(name);
  const form=id("chat-form"), day=id("chat-as-of"), question=id("chat-question");
  const model=id("chat-model"), mode=id("chat-mode");
  let latestDay, todaySearch, selectedModel="", currentMode=mode.value, researchDay;
  const transcript=id("chat-transcript"), viewport=id("chat-viewport"), empty=id("chat-empty");
  const submit=id("chat-send"), stop=id("chat-stop"), feedback=id("chat-feedback");
  const index=id("turn-list"), latest=id("to-latest"), subject=id("chat-context");
  const examples=[...document.querySelectorAll("[data-chat-question]")];
  const names=new Map(), inlineCharts=[], handles=new Map();
  const savedChats=window.FinChatHistory, reports=window.FinChatReport;
  let savedSession, archiveDates;
  let enabled=false, running, context, currentDay=day.value, sessionId, pickedDay=false, ended=false;
  const toolLabels=new Map(Object.entries({
    overview:"图谱概览", search_entities:"实体检索", related_stocks:"关联公司",
    search_industry_evidence:"产业公告", read_industry_evidence:"公告原文",
    search_disclosure_pages:"财报全文", historical_business_context:"业务与同行",
    historical_market_context:"历史行情", historical_filing_financials:"财务报表",
    historical_peer_financials:"同行财务对比", five_day_forecast:"归档预测",
    stock_outlook:"个股分析", quant_research:"量化分析", screen_stocks:"个股筛选",
    live_forecast:"五日预测", live_backtest:"策略回测", analyze_portfolio:"组合分析",
    compare_forecast:"预测对照", read_source:"原始资料", business_peers:"可比同行",
    industry_chain:"产业链", sector_connections:"板块关联", market_events:"市场事件",
    sector_rotation:"板块轮动", sector_timing:"板块择时", web_search:"公开搜索"
  }));
  let ceiling;
  const allowed=date=>Boolean(ceiling && iso(date) && date<=ceiling);
  const validDay=()=>allowed(day.value) && day.validity.valid;
  const todayDay=()=>iso(todaySearch?.today)?todaySearch.today:undefined;
  const beijingDay=()=>new Date(Date.now()+8*3600000).toISOString().slice(0,10);
  // A saved transcript can be revised in another tab. Only this exact, live
  // revision may resume a model session; handles never go into browser storage.
  function bindSession(saved) {
    if (savedSession) handles.delete(savedSession.id);
    savedSession=saved;
    if (!sessionId) return;
    handles.set(saved.id,{sessionId,revision:saved.revision,day:saved.day,selectedModel,currentMode});
    if (handles.size>12) handles.delete(handles.keys().next().value);
  }
  function invalidate() {
    if (savedSession) handles.delete(savedSession.id);
    sessionId=undefined;
    context=undefined;
  }
  const draftKey=()=>savedSession?.id ?? ["pi:new",currentDay,currentMode,selectedModel].join(":");
  const rememberDraft=()=>savedChats.draft(draftKey(),question.value);
  function refill(text) {
    if (question.value.trim() && question.value!==text) {
      feedback.textContent="输入框已有草稿。请先发送或清空，再填入这条问题。";
    } else {
      question.value=text;
      rememberDraft();
      feedback.textContent="问题已填入，可修改后发送。";
      sync();
    }
    focusInput();
  }
  // Older servers can still send the runtime name in setup/error messages.
  // Leave the assistant's actual answer and quoted disclosures untouched.
  function displayNote(text) {
    return String(text).replace(/\bPi\b/gi,"FinGraghAgent");
  }

  function sync() {
    const busy=Boolean(running);
    // The next question can be drafted while a turn is in flight. Never send it automatically.
    form.setAttribute("aria-busy",String(busy));
    model.disabled=busy || !enabled || !selectedModel;
    mode.disabled=busy || !ceiling;
    const online=currentMode==="today";
    day.hidden=online;
    day.disabled=busy || !ceiling || online;
    model.title=model.selectedOptions[0]?.textContent || "";
    submit.hidden=busy;
    const notice=id("today-notice");
    notice.hidden=!online;
    notice.textContent=todaySearch?.web_search===true ? "今天可联网，搜索仅发送公开关键词" : "联网搜索暂不可用";
    submit.disabled=busy || !enabled || (online ? !todayDay() || !todaySearch?.enabled : !validDay()) || !question.value.trim();
    stop.hidden=!busy;
    examples.forEach(b=>{ b.hidden=online; b.disabled=busy || online; });
    id("saved-chat-list").disabled=busy || !ceiling;
    id("open-forecast-dates").disabled=busy || !ceiling;
    transcript.querySelectorAll(".archive-compare,.suggest-followup,.turn-refine").forEach(b=>b.disabled=busy);
    id("chat-history").hidden=!transcript.childElementCount;
    question.placeholder=busy ? "可以先写下一个问题…" : ended ? "新对话，请写明研究对象…" :
      sessionId ? "继续追问，或换一个研究对象…" : "问 FinGraghAgent…";
    question.style.height="auto";
    question.style.height=question.scrollHeight+"px";
    const stocks=context?.as_of===day.value && context.stocks;
    const companies=Array.isArray(stocks) ? stocks.map(s=>names.get(s)||s) : [];
    subject.hidden=!ended && !companies.length;
    const list=companies.length>2 ? companies.slice(0,2).join("、")+"等 "+companies.length+" 家" : companies.join("、");
    subject.textContent=ended ? "对话已结束。再次发送会开启新对话，不含上文。" :
      subject.hidden ? "" : "上一问："+list;
    subject.title=companies.join("、");
  }
  function reset() {
    clear();
    ended=false;
    inlineCharts.splice(0).forEach(observer=>observer.disconnect());
    currentDay=day.value;
    if (running) invalidate();
    savedSession=undefined;
    // A late response cannot reattach an old session after a reset, even
    // if the user returns to the previous research date before it arrives.
    running?.abort("reset");
    running=undefined; sessionId=undefined; context=undefined;
    index.querySelector("ol").replaceChildren();
    transcript.replaceChildren();
    latest.hidden=true;
    empty.hidden=false;
    feedback.textContent="";
    sync();
  }
  function focusInput() { question.focus({preventScroll:true}); }
  function reveal(row,answer) {
    requestAnimationFrame(()=>{
      if (!row.isConnected) return;
      const top=row.getBoundingClientRect().top;
      // Keep the question in view when possible, but don't clip a short
      // illustrated answer halfway through its chart on a narrow screen.
      const chart=answer?.querySelector(".ink-chart");
      const start=answer && (row.offsetHeight>viewport.clientHeight*.4 ||
        (chart && chart.getBoundingClientRect().bottom-top>viewport.clientHeight)) ? answer : row;
      viewport.scrollTop+=start.getBoundingClientRect().top-viewport.getBoundingClientRect().top;
    });
  }
  function turn(role,title,content) {
    const node=el("article","research-turn "+role);
    const label=el("h3","",title);
    label.tabIndex=-1;
    node.append(label,content);
    empty.hidden=true;
    transcript.append(node);
    if (role==="user") {
      const item=el("li");
      item.append(button("",content.textContent,()=>{
        index.close(); reveal(node); label.focus({preventScroll:true});
      }));
      index.querySelector("ol").append(item);
    }
    return node;
  }
  function userTurn(body,archive=false) {
    const row=turn("user",archive?"本地查证":"你",el("p","research-answer",body.question));
    const date=el("time","turn-research-day",(body.mode==="today"?"今天 ":"研究日 ")+body.as_of);
    date.dateTime=body.as_of;
    row.querySelector("h3").append(date);
    if (!archive) row.append(button("turn-refine","改写问题",()=>refill(body.question)));
    return row;
  }
  async function preserve(previous,body,data,startedAt,inspect=false) {
    const {session_id:_liveHandle,...payload}=data;
    return savedChats.save(previous,{
      req:{label:body.question,inspect,body:{as_of:body.as_of,...(inspect?{tool:"compare_forecast"}:{})}},
      payload,
    },{context:data.research_context,mode:inspect&&!previous?"archive":"model",title:body.question,startedAt});
  }
  function restore(saved) {
    if (running || !allowed(saved.day)) return false;
    rememberDraft();
    const previous=saved.turns.find(turn=>!turn.req.inspect)?.payload;
    const match=Array.from(model.options).find(option=>option.value===previous?.model_selector);
    if (match) selectedModel=model.value=match.value;
    const savedToday=previous?.mode==="today";
    currentMode=mode.value=savedToday && todaySearch?.enabled && saved.day===todayDay() && saved.day===beijingDay() ? "today" : "research";
    if (currentMode==="research") researchDay=saved.day;
    day.value=saved.day;
    pickedDay=true;
    reset();
    savedSession=saved;
    const handle=handles.get(saved.id);
    if (handle?.revision===saved.revision && handle.day===saved.day &&
        handle.currentMode===currentMode && handle.selectedModel===selectedModel) sessionId=handle.sessionId;
    context=sessionId?saved.context:undefined;
    ended=!sessionId;
    question.value=savedChats.draft(draftKey());
    for (const {req,payload} of saved.turns) {
      const body={as_of:saved.day,question:req.label,mode:payload.mode};
      userTurn(body,req.inspect);
      render(payload,body,false,req.inspect);
    }
    feedback.textContent=sessionId?"已恢复会话，可以继续追问。":"已恢复历史记录。再次发送时，请写明研究对象。";
    if (previous?.model_selector && !match) feedback.textContent="原模型未配置，已恢复历史记录。请确认当前模型后再发送。";
    sync();
    requestAnimationFrame(()=>{ viewport.scrollTop=viewport.scrollHeight; viewport.focus({preventScroll:true}); });
    return true;
  }
  function evidenceButtons(view,body,partial) {
    const section=el("section","answer-evidence");
    section.append(el("h4","","原文依据"));
    const links=el("div","answer-evidence-links"), seen=new Set();
    for (const source of view.entries) {
      const issuer=source.symbol?(names.get(source.symbol)||source.symbol):source.title;
      if (seen.has(issuer)) continue;
      seen.add(issuer);
      const page=source.page?"第 "+source.page+" 页":"原文";
      const control=button("answer-source",issuer+" · "+page,()=>open(view,body.question,partial,control,source));
      control.setAttribute("aria-label","定位 "+issuer+" · "+source.title+" · "+page);
      links.append(control);
      if (seen.size===3) break;
    }
    section.append(links);
    return section;
  }
  // Preserve the compact one-line trace for ordinary calls. Each detail is
  // derived from the dated tool response, never from raw arguments or logs.
  const callStates = new Map(Object.entries({
    ok:"完成", partial:"部分结果", unavailable:"数据不足", not_found:"未查到匹配记录",
    no_visible_documents:"研究日内无可见公告", archive_unavailable:"本地索引不可用",
    invalid_date:"日期不符，已忽略", no_chart:"图表数据不完整", failed:"调用失败",
    offline:"搜索暂不可用", invalid:"关键词不符合公开搜索范围", disabled:"本次未联网", empty:"未找到公开线索"
  }));
  function webLeads(rows) {
    if (!Array.isArray(rows)) return null;
    const list=el("ul","web-search-leads");
    for (const row of rows.slice(0,5)) {
      let url;
      try { url=new URL(row?.url); } catch { continue; }
      if (url.protocol!=="https:" || url.username || url.password || (url.port && url.port!=="443") ||
          !/^(?:[a-z0-9-]+\.)+[a-z]{2,63}$/.test(url.hostname) || /\.(?:local|localhost|internal|lan|home)$/.test(url.hostname) ||
          typeof row.title!=="string" || !row.title.trim()) continue;
      const li=el("li");
      const link=el("a","",row.title.slice(0,120));
      link.href=url.href;
      link.target="_blank";
      link.rel="noopener noreferrer";
      li.append(link);
      if (typeof row.retrieved_at==="string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(row.retrieved_at)) {
        const stamp=el("time",""," · "+row.retrieved_at.slice(0,16).replace("T"," ")+" 检索");
        stamp.dateTime=row.retrieved_at;
        li.append(stamp);
      }
      if (typeof row.snippet==="string" && row.snippet) li.append(el("p","",row.snippet.slice(0,280)));
      list.append(li);
    }
    if (!list.childElementCount) return null;
    const block=el("section","web-leads-block");
    block.append(el("p","","未核验的公开搜索线索 · 检索时间不等于发布时间"),list);
    return block;
  }
  function toolTrace(data,tools,view,body,partial) {
    const trace=el("details","research-tools"), steps=el("ol");
    const details=Array.isArray(data.tool_details)?data.tool_details:[];
    const states=[];
    for (const [i,tool] of tools.entries()) {
      const info=details[i], name=toolLabels.get(tool?.name)||"研究工具";
      const state=callStates.get(info?.status)||(tool?.ok===true?"完成":"未完成");
      const item=el("li","",name+" · "+state+(info?.superseded?" · 较早的计算":""));
      states.push(state);
      if (typeof info?.summary==="string") item.append(el("div","",info.summary.slice(0,280)));
      if (tool?.name==="web_search" && body.mode==="today") {
        const leads=webLeads(info?.web_sources);
        if (leads) item.append(leads);
      }
      if (Array.isArray(info?.excluded)) {
        const skipped=info.excluded.slice(0,6).map(code=>names.get(code)||code);
        item.append(el("div","","未纳入："+skipped.join("、")));
      }
      const indices=Array.isArray(info?.source_indices)?info.source_indices.slice(0,60):[];
      const refs=indices.filter(n=>Number.isInteger(n)&&n>=0&&n<60).map(n=>data.evidence?.[n]);
      const figures=view.artifacts.filter(a=>a.tool_index===i);
      const section=snapshot({evidence:refs,artifacts:figures},body.as_of);
      if (section.entries.length || figures.length) {
        const link=button("answer-source",figures.length?"查看本次计算 ↗":"查看本次出处 ↗",()=>{
          open(section,body.question,partial,link);
          id("tool-folio").querySelector(".folio-scroll").focus({preventScroll:true});
        });
        link.setAttribute("aria-label","第 "+(i+1)+" 次调用 · "+name+" · "+link.textContent);
        item.append(link);
      }
      steps.append(item);
    }
    const issues=states.filter(s=>s!=="完成");
    const summary=tools.length===1 ? (toolLabels.get(tools[0]?.name)||"研究工具")+(issues.length?" · "+states[0]:"") :
      tools.length+" 次工具调用"+(issues.length?" · "+(issues.length===1?issues[0]:issues.length+" 项需留意"):"");
    trace.append(el("summary","",summary+" · 截至 "+body.as_of),steps);
    return trace;
  }
  function render(data,body,partial=false,archive=false) {
    // Tool results may include incidental records. They are not citations or
    // claims by the model: only its actual answer belongs in the message.
    const view=snapshot(data,body.as_of);
    const row=partial ?
      turn("failure","未生成完整回答",el("p","turn-warning",
        view.entries.length || view.artifacts.length ? "已取得的资料保留在本轮底稿中。" : "可展开查看本轮工具记录。")) :
      turn("assistant",archive?"归档查证":"FinGraghAgent",archive?
        el("p","research-answer",view.artifacts.length?"归档结果包含 "+view.artifacts.length+" 项图表与数据。":"当前研究日没有匹配的归档结果。") :
        inlineAnswer(data,view,inlineCharts));
    const tools=Array.isArray(data.tools) ? data.tools.slice(0,24) : [];
    const highlights=reports.highlights(view,tools);
    if (highlights) row.querySelector("h3").after(highlights);
    if (tools.length) row.querySelector("h3").after(toolTrace(data,tools,view,body,partial));
    const {gaps,notes}=reports.splitWarnings(view.warnings);
    if (!Array.isArray(data.tool_details)) {
      const unavailable=tools.filter(tool=>tool?.ok===false).map(tool=>toolLabels.get(tool.name)||"研究工具");
      if (unavailable.length) gaps.push("未取得可核验记录："+[...new Set(unavailable)].join("、")+"。");
    }
    if (gaps.length) {
      const block=el("section","result-gaps");
      block.append(el("h4","","数据缺项"),...gaps.map(text=>el("p","",displayNote(text))));
      row.append(block);
    }
    notes.forEach(text=>row.append(el("p","turn-warning",displayNote(text))));
    const actions=el("div","turn-actions");
    if (view.entries.length || view.artifacts.length) {
      const show=button("open-results","查看研究底稿 ↗",()=>{
        open(view,body.question,partial,show);
        id("tool-folio").querySelector(".folio-scroll").focus({preventScroll:true});
      });
      actions.append(show);
    }
    if (view.entries.length) row.append(evidenceButtons(view,body,partial));
    if (!partial && !archive) {
      const stockContext=data.research_context;
      const stocks=stockContext?.as_of===body.as_of && Array.isArray(stockContext.stocks)
        ? [...new Set(stockContext.stocks)].filter(s=>names.has(s)).slice(0,2) : [];
      const companies=stocks.map(s=>names.get(s)).join("、");
      const forecast=tools.some((tool,i)=>tool?.ok && !data.tool_details?.[i]?.superseded && /forecast/.test(tool.name));
      if (forecast && stocks.length===2) {
        actions.append(button("archive-compare","归档对比前两家",()=>compareArchive(body.as_of,stocks,companies)));
        actions.append(button("suggest-followup","追问预测差异",()=>refill("请对比"+companies+"的两组五日预测，说明差异与可核验的依据。")));
      } else if (view.entries.length) {
        actions.append(button("suggest-followup","追问出处",()=>refill("请补充可核验的公告或财报出处，标明披露日期和页码。")));
      }
      const copy=button("copy-turn","复制回答",async()=>{
        try {
          await navigator.clipboard.writeText(data.answer);
          copy.textContent="已复制";
          setTimeout(()=>copy.textContent="复制回答",1800);
        } catch { feedback.textContent="浏览器未允许复制。可选中回答后手动复制。"; }
      });
      actions.append(copy);
    }
    if (view.artifacts.length || view.entries.length || data.answer) {
      const copy=button("copy-turn","复制研究摘要",()=>reports.copy(view,body.question,archive?"":data.answer,partial,copy));
      actions.append(copy);
    }
    row.append(actions);
    return row;
  }
  async function compareArchive(asOf,stocks,companies) {
    if (running || !validDay() || day.value!==asOf) return;
    const controller=new AbortController();
    const body={as_of:asOf,question:"本地五日归档对比 · "+companies};
    const startedAt=Date.now(), previous=savedSession, startKey=draftKey();
    const user=userTurn(body,true);
    running=controller;
    sync();
    const timer=setTimeout(()=>controller.abort("timeout"),45000);
    try {
      const response=await fetch("/api/research/chat/inspect",{
        method:"POST",headers:{"Content-Type":"application/json"},signal:controller.signal,
        body:JSON.stringify({as_of:asOf,tool:"compare_forecast",arguments:{stocks,include_path:true}}),
      });
      const payload=await response.json();
      if (running!==controller) return;
      if (!response.ok || payload.as_of!==asOf) throw Error(typeof payload.detail==="string"?payload.detail:"未找到相同研究日的预测归档。");
      const reply=render(payload,body,false,true);
      const record=await preserve(previous,body,payload,startedAt,true);
      if (running!==controller) return;
      bindSession(record.session);
      if (startKey!==draftKey()) {
        rememberDraft();
        savedChats.draft(startKey,"");
      }
      reply.querySelector(".open-results")?.click();
      reveal(user,reply);
      feedback.textContent=record.saved?"已查阅本地归档。":"已完成查证，但浏览器未能保存本轮。";
    } catch (error) {
      if (running===controller) turn("failure","归档查证未完成",el("p","turn-warning",
        controller.signal.aborted?"已停止等待。":error.message));
    } finally {
      clearTimeout(timer);
      if (running===controller) { running=undefined; sync(); }
    }
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    const text=question.value.trim();
    if (!enabled || running || !text) return;
    const outgoingMode=currentMode;
    if (outgoingMode==="today") {
      if (todayDay()!==beijingDay()) await check();
      if (currentMode!=="today" || !enabled || running || !todaySearch?.enabled || todayDay()!==beijingDay()) {
        feedback.textContent="当前日期已变或「今天」不可用，请重新检查本机服务。";
        return;
      }
      if (currentDay!==todayDay()) changeScope("today",todayDay());
    } else {
      if (!validDay()) return;
      if (day.value!==currentDay) { changeScope("research",day.value); return; }
    }
    const body={as_of:outgoingMode==="today" ? todayDay() : day.value,question:text,mode:outgoingMode};
    if (selectedModel) body.model_selector=selectedModel;
    if (sessionId) body.session_id=sessionId;
    const previous=sessionId?savedSession:undefined;
    const startKey=draftKey(), startedAt=Date.now();
    transcript.querySelector(".retry-request")?.remove();
    if (ended) {
      transcript.append(el("p","session-break","新对话"));
      ended=false;
    }
    const controller=new AbortController();
    running=controller;
    clear();
    const user=userTurn(body);
    const pending=el("p","pending-note","FinGraghAgent 正在分析…");
    transcript.append(pending);
    question.value="";
    feedback.textContent="";
    sync();
    user.querySelector("h3").focus({preventScroll:true});
    reveal(user);
    const timer=setTimeout(()=>controller.abort("timeout"),180000);
    let result, interrupted=true, follow;
    try {
      const response=await fetch(endpoint,{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:controller.signal,
      });
      const data=await response.json().catch(()=>null);
      if (running!==controller) return;
      if (controller.signal.aborted) throw Error();
      follow=atBottom();
      if (!response.ok) {
        interrupted=response.status===409 || response.headers.get("X-Fin-Session")==="ended";
        if (data?.partial?.as_of===body.as_of) result=render(data.partial,body,true);
        const detail=typeof data?.detail==="string" ? displayNote(data.detail.slice(0,520)) : "暂时无法完成这次研究，请稍后重试。";
        throw new Error(detail,{cause:"display"});
      }
      if (!data || data.as_of!==body.as_of ||
          typeof data.session_id!=="string" || !data.session_id.trim() ||
          typeof data.answer!=="string" || !data.answer.trim())
        throw new Error("未收到当前研究日的有效回答。",{cause:"display"});
      result=render(data,body);
      sessionId=data.session_id;
      context=data.research_context?.as_of===body.as_of ? data.research_context : undefined;
      try {
        const record=await preserve(previous,body,data,startedAt);
        if (running!==controller) return;
        bindSession(record.session);
        savedChats.draft(startKey,"");
        rememberDraft();
        if (!record.saved) feedback.textContent="浏览器未能保存会话，刷新后可能丢失。";
      } catch {
        if (running===controller) feedback.textContent="浏览器未能保存会话，刷新后可能丢失。";
      }
    } catch (error) {
      if (running!==controller) return;
      if (interrupted && sessionId) {
        invalidate();
        ended=true;
      }
      const drafting=Boolean(question.value.trim());
      if (!drafting) question.value=text;
      rememberDraft();
      const warning=controller.signal.aborted ?
        (controller.signal.reason==="timeout"?"请求等待超时。":"已停止等待，已发出的请求可能仍在运行。") :
        error.cause==="display" ? error.message : "未能读取研究结果，请检查服务是否连接。";
      follow ??= atBottom();
      const note=el("p","turn-warning",warning);
      if (result) result.append(note);
      else result=turn("failure","本轮未完成",note);
      result.append(button("retry-request",ended?"用新对话重试":"重试原问题",()=>{
        if (running) return;
        if (question.value.trim() && question.value.trim()!==text) {
          feedback.textContent="输入框中有未发送的草稿，请先发送或清空。"; return;
        }
        question.value=text; sync(); form.requestSubmit();
      }));
      feedback.textContent=drafting ? "已保留正在编辑的草稿。" : "已保留原问题。";
    } finally {
      clearTimeout(timer); pending.remove();
      if (running!==controller) return;
      const stillHere=user.contains(document.activeElement) || document.activeElement===stop;
      running=undefined; sync();
      if (follow && result) {
        if (stillHere) result.querySelector("h3").focus({preventScroll:true});
        reveal(user,result);
      }
    }
  };
  stop.onclick=()=>running?.abort("cancel");
  id("chat-clear").onclick=()=>{
    if (savedSession) rememberDraft();
    else savedChats.draft(draftKey(),"");
    question.value=""; reset(); focusInput();
  };
  function changeScope(nextMode,nextDay,nextModel=selectedModel) {
    if (running || !(nextMode==="today" ? iso(nextDay) : allowed(nextDay))) {
      mode.value=currentMode;
      model.value=selectedModel;
      sync();
      return;
    }
    if (currentMode===nextMode && currentDay===nextDay && selectedModel===nextModel) return;
    const hadTurns=transcript.childElementCount>0;
    const draft=question.value, oldKey=draftKey();
    const changedModel=nextModel!==selectedModel;
    const changedMode=nextMode!==currentMode;
    rememberDraft();
    pickedDay=true;
    currentMode=mode.value=nextMode;
    selectedModel=model.value=nextModel;
    day.value=nextDay;
    if (nextMode==="research") researchDay=nextDay;
    reset();
    question.value=savedChats.draft(draftKey());
    if (!changedMode && !hadTurns && !question.value && draft) {
      question.value=draft;
      savedChats.draft(oldKey,"");
      rememberDraft();
    }
    if (nextMode==="today" && !todaySearch?.enabled) feedback.textContent="当前服务未提供「今天」，可以继续使用研究日。";
    else if (hadTurns) feedback.textContent=changedModel?"已切换模型，开启新对话。":"已切换资料范围，开启新对话。";
    sync();
  }
  model.onchange=()=>changeScope(currentMode,currentDay,model.value);
  mode.onchange=()=>changeScope(mode.value,mode.value==="today"?todayDay() || ceiling:researchDay || latestDay || ceiling);
  day.addEventListener("change",()=>{
    if (validDay()) changeScope("research",day.value);
    sync();
  });
  day.oninput=()=>{ pickedDay=true; sync(); };
  question.oninput=()=>{ if (currentDay) rememberDraft(); feedback.textContent=""; sync(); };
  question.onkeydown=e=>{
    if (e.key!=="Enter" || e.shiftKey || e.isComposing || e.keyCode===229) return;
    e.preventDefault();
    if (!submit.disabled) form.requestSubmit();
  };
  examples.forEach(b=>b.onclick=()=>{
    if (question.value.trim() && !examples.some(item=>item.dataset.chatQuestion===question.value)) {
      feedback.textContent="输入框中有未发送的草稿。先发送或清空，再切换问题。";
    } else { question.value=b.dataset.chatQuestion; rememberDraft(); }
    sync(); focusInput();
  });
  const resources=document.querySelector(".resource-links");
  document.addEventListener("click",event=>{
    if (!resources.contains(event.target)) resources.open=false;
  });
  resources.addEventListener("keydown",event=>{
    if (event.key==="Escape") { resources.open=false; resources.querySelector("summary").focus(); }
  });
  id("chat-history").onclick=()=>index.showModal();
  id("saved-chat-list").onclick=()=>savedChats.open(savedSession?.id,restore,deleted=>{
    handles.delete(deleted);
    if (deleted===savedSession?.id) { question.value=""; reset(); }
  },session=>allowed(session.day));
  const dateDialog=id("forecast-dates-dialog");
  const dateSelect=id("forecast-dates-select"), applyDate=id("apply-forecast-date"), dateNote=id("forecast-dates-note");
  id("close-forecast-dates").onclick=()=>dateDialog.close();
  id("open-forecast-dates").onclick=async()=>{
    if (running || !ceiling || dateDialog.open) return;
    dateSelect.replaceChildren();
    applyDate.disabled=dateSelect.disabled=true;
    dateNote.textContent="正在读取预测日期…";
    dateDialog.showModal();
    try {
      if (!archiveDates) {
        const response=await fetch("/api/forecast/dates");
        if (!response.ok) throw Error();
        const data=await response.json();
        archiveDates=[...new Set(data.dates.filter(value=>iso(value)))].sort().reverse();
      }
      if (!dateDialog.open) return;
      const dates=archiveDates.filter(allowed);
      if (!dates.length) { dateNote.textContent="当前没有可查的预测归档。"; return; }
      for (const date of dates) dateSelect.add(new Option(date,date));
      const nearest=dates.find(date=>date<=day.value);
      dateSelect.value=nearest ?? dates.at(-1);
      dateNote.textContent=nearest && nearest!==day.value?
        day.value+" 无预测归档，已选中此前最近的可查日。":"共 "+dates.length+" 个有预测的研究日。";
      applyDate.disabled=dateSelect.disabled=false;
    } catch { dateNote.textContent="暂时无法读取预测日期，请关闭后重试。"; }
  };
  id("forecast-dates-form").onsubmit=event=>{
    event.preventDefault();
    if (running || !allowed(dateSelect.value) || !archiveDates?.includes(dateSelect.value)) return;
    pickedDay=true;
    day.value=dateSelect.value;
    day.dispatchEvent(new Event("change"));
    dateDialog.close();
    day.focus({preventScroll:true});
  };
  id("dismiss-list").onclick=()=>index.close();
  latest.onclick=()=>{ viewport.scrollTop=viewport.scrollHeight; focusInput(); };
  const atBottom=()=>viewport.scrollHeight-viewport.scrollTop-viewport.clientHeight<35;
  const update=()=>{ latest.hidden=!empty.hidden || atBottom(); };
  viewport.addEventListener("scroll",update,{passive:true});
  const bounds=new ResizeObserver(update);
  bounds.observe(transcript); bounds.observe(viewport);
  async function check() {
    const again=id("check-again");
    again.disabled=true;
    ceiling=undefined;
    enabled=false;
    sync();
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),12000);
    let config;
    try {
      const response=await fetch(endpoint+"/status",{cache:"no-store",signal:controller.signal});
      if (response.ok) config=await response.json();
    } catch { /* A broken connection is distinct from a missing model. */ }
    finally { clearTimeout(timer); again.disabled=false; }
    ceiling=iso(config?.ceiling)?config.ceiling:undefined;
    enabled=Boolean(ceiling && config?.available===true && config.offline!==true);
    todaySearch=enabled ? config?.today_search : undefined;
    id("chat-setup").hidden=enabled;
    if (enabled) id("chat-setup").open=false;
    const status=id("chat-status");
    status.textContent=enabled ? "可发送" : config ? "未开启对话，可先写问题" : "服务未连接";
    status.dataset.mode=enabled ? "live" : "archive";
    id("setup-reason").textContent=enabled ? "" :
      displayNote(config?.reason || "请检查本机服务是否启动，并通过 localhost 或 127.0.0.1 访问。");
    if (ceiling) day.max=ceiling;
    if (savedSession && !allowed(savedSession.day)) {
      rememberDraft();
      question.value="";
      pickedDay=false;
      reset();
    }
    latestDay=allowed(config?.default_as_of)?config.default_as_of:undefined;

    const models=enabled && Array.isArray(config.models)?config.models:[];
    const previousModel=selectedModel;
    model.replaceChildren(...models.map(m=>new Option(m.label,m.selector)));
    if (models.some(m=>m.selector===previousModel)) model.value=previousModel;
    if (!models.length) model.add(new Option(enabled?"默认模型":"未配置模型",""));
    selectedModel=model.value;
    if (!sessionId && !running && !savedSession && ceiling) {
      if (currentMode==="today") {
        const next=todayDay() || ceiling;
        if (currentDay!==next) {
          const draft=question.value;
          if (currentDay) rememberDraft();
          currentDay=day.value=next;
          question.value=savedChats.draft(draftKey()) || draft;
        }
      } else if (!pickedDay || !allowed(day.value)) {
        currentMode=mode.value="research";
        researchDay=currentDay=day.value=latestDay || ceiling;
      }
      // A fast typist may have started a draft before the server returned the archive date.
      if (!question.value) question.value=savedChats.draft(draftKey());
      else rememberDraft();
    }
    if (Array.isArray(config?.universe)) config.universe.forEach(c=>names.set(c.symbol,c.name));
    sync();
  }
  id("check-again").onclick=check;
  check();
})();
