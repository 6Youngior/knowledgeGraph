// Pi owns the conversation. This page keeps only an opaque, in-memory session handle.
(() => {
  "use strict";
  const { el, iso }=window.FinView;
  const { button, clear, open, inlineAnswer, snapshot }=window.FinResults;
  const endpoint="/api/research/pi-chat";
  const id=name=>document.getElementById(name);
  const form=id("chat-form"), day=id("chat-as-of"), question=id("chat-question");
  const transcript=id("chat-transcript"), viewport=id("chat-viewport"), empty=id("chat-empty");
  const submit=id("chat-send"), stop=id("chat-stop"), feedback=id("chat-feedback");
  const index=id("turn-list"), latest=id("to-latest"), subject=id("chat-context");
  const examples=[...document.querySelectorAll("[data-chat-question]")];
  const names=new Map(), inlineCharts=[];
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
    sector_rotation:"板块轮动", sector_timing:"板块择时"
  }));
  const validDay=()=>iso(day.value) && day.validity.valid;
  // Older servers can still send the runtime name in setup/error messages.
  // Leave the assistant's actual answer and quoted disclosures untouched.
  function displayNote(text) {
    return String(text).replace(/\bPi\b/gi,"FinGraghAgent");
  }

  function sync() {
    const busy=Boolean(running);
    // The next question can be drafted while a turn is in flight. Never send it automatically.
    form.setAttribute("aria-busy",String(busy));
    submit.hidden=busy;
    submit.disabled=busy || !enabled || !validDay() || !question.value.trim();
    stop.hidden=!busy;
    examples.forEach(b=>b.disabled=busy);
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
    window.FinToday?.clear();
    ended=false;
    inlineCharts.splice(0).forEach(observer=>observer.disconnect());
    currentDay=day.value;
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
  function render(data,body,partial=false) {
    // Tool results may include incidental records. They are not citations or
    // claims by the model: only its actual answer belongs in the message.
    const view=snapshot(data,body.as_of);
    const row=partial ?
      turn("failure","模型回答中断",el("p","turn-warning","已返回的工具记录可在底稿查看。")) :
      turn("assistant","FinGraghAgent",inlineAnswer(data,view,inlineCharts));
    const tools=Array.isArray(data.tools) ? data.tools.slice(0,24) : [];
    if (tools.length) {
      const trace=el("details","research-tools");
      const succeeded=tools.filter(t=>t?.ok===true).length;
      const steps=el("ol");
      const label=t=>toolLabels.get(t?.name)||"研究工具";
      for (const t of tools) {
        const item=el("li","",label(t)+(t?.ok===true ? " · 完成" : " · 未完成"));
        steps.append(item);
      }
      const summary=tools.length===1 && succeeded ? label(tools[0]) :
        succeeded===tools.length ? tools.length+" 次工具调用" : succeeded+"/"+tools.length+" 次调用完成";
      trace.append(el("summary","",summary+" · 截至 "+body.as_of),steps);
      row.querySelector("h3").after(trace);
    }
    view.warnings.forEach(text=>row.append(el("p","turn-warning",displayNote(text))));
    const actions=el("div","turn-actions");
    if (view.entries.length || view.artifacts.length) {
      const show=button("open-results","查看研究底稿 ↗",()=>{
        open(view,body.question,partial,show);
        id("tool-folio").querySelector(".folio-scroll").focus({preventScroll:true});
      });
      actions.append(show);
    }
    if (!partial) {
      const copy=button("copy-turn","复制回答",async()=>{
        try {
          await navigator.clipboard.writeText(data.answer);
          copy.textContent="已复制";
          setTimeout(()=>copy.textContent="复制回答",1800);
        } catch { feedback.textContent="浏览器未允许复制。可选中回答后手动复制。"; }
      });
      actions.append(copy);
    }
    row.append(actions);
    return row;
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    const text=question.value.trim();
    if (!enabled || running || !text || !validDay()) return;
    if (day.value!==currentDay) reset();
    const body={as_of:day.value,question:text};
    if (sessionId) body.session_id=sessionId;
    transcript.querySelector(".retry-request")?.remove();
    if (ended) {
      transcript.append(el("p","session-break","新对话"));
      ended=false;
    }
    const controller=new AbortController();
    running=controller;
    clear();
    const user=turn("user","你",el("p","research-answer",text));
    const pending=el("p","pending-note","FinGraghAgent 正在分析…");
    transcript.append(pending);
    question.value="";
    feedback.textContent="";
    sync();
    user.querySelector("h3").focus({preventScroll:true});
    reveal(user);
    const timer=setTimeout(()=>controller.abort("timeout"),180000);
    let result, interrupted=true;
    try {
      const response=await fetch(endpoint,{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:controller.signal,
      });
      const data=await response.json().catch(()=>null);
      if (running!==controller) return;
      if (controller.signal.aborted) throw Error();
      if (!response.ok) {
        interrupted=response.status===409 || response.headers.get("X-Fin-Session")==="ended";
        if (data?.partial?.as_of===body.as_of) render(data.partial,body,true);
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
    } catch (error) {
      if (running!==controller) return;
      if (interrupted && sessionId) {
        sessionId=undefined;
        context=undefined;
        ended=true;
      }
      const drafting=Boolean(question.value.trim());
      if (!drafting) question.value=text;
      const warning=controller.signal.aborted ?
        (controller.signal.reason==="timeout"?"请求等待超时。":"已停止等待，已发出的请求可能仍在运行。") :
        error.cause==="display" ? error.message : "未能读取研究结果，请检查服务是否连接。";
      result=turn("failure","本轮未完成",el("p","turn-warning",warning));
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
      if (stillHere && result) {
        result.querySelector("h3").focus({preventScroll:true});
        if (user.getBoundingClientRect().bottom>=viewport.getBoundingClientRect().top)
          reveal(user,result);
      }
    }
  };
  stop.onclick=()=>running?.abort("cancel");
  id("chat-clear").onclick=()=>{ question.value=""; reset(); focusInput(); };
  day.addEventListener("change",()=>{
    if (validDay() && day.value!==currentDay) {
      const hadTurns=transcript.childElementCount>0;
      reset();
      if (hadTurns) feedback.textContent="研究日已切换，对话与上一轮底稿已清空。";
    }
    sync();
  });
  day.oninput=()=>{ pickedDay=true; sync(); };
  question.oninput=()=>{ feedback.textContent=""; sync(); };
  question.onkeydown=e=>{
    if (e.key!=="Enter" || e.shiftKey || e.isComposing || e.keyCode===229) return;
    e.preventDefault();
    if (!submit.disabled) form.requestSubmit();
  };
  examples.forEach(b=>b.onclick=()=>{
    if (question.value.trim() && !examples.some(item=>item.dataset.chatQuestion===question.value)) {
      feedback.textContent="输入框中有未发送的草稿。先发送或清空，再切换问题。";
    } else question.value=b.dataset.chatQuestion;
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
  id("dismiss-list").onclick=()=>index.close();
  latest.onclick=()=>{ viewport.scrollTop=viewport.scrollHeight; focusInput(); };
  const update=()=>{ latest.hidden=!empty.hidden || viewport.scrollHeight-viewport.scrollTop-viewport.clientHeight<35; };
  viewport.addEventListener("scroll",update,{passive:true});
  const bounds=new ResizeObserver(update);
  bounds.observe(transcript); bounds.observe(viewport);
  async function check() {
    const again=id("check-again");
    again.disabled=true;
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),12000);
    let config;
    try {
      const response=await fetch(endpoint+"/status",{cache:"no-store",signal:controller.signal});
      if (response.ok) config=await response.json();
    } catch { /* A broken connection is distinct from a missing model. */ }
    finally { clearTimeout(timer); again.disabled=false; }
    enabled=config?.available===true && config.offline!==true;
    window.FinToday?.configure(enabled && config?.today_search);
    id("chat-setup").hidden=enabled;
    if (enabled) id("chat-setup").open=false;
    const status=id("chat-status");
    status.textContent=enabled ? "可发送" : config ? "未开启对话，可先写问题" : "服务未连接";
    status.dataset.mode=enabled ? "live" : "archive";
    id("setup-reason").textContent=enabled ? "" :
      displayNote(config?.reason || "请检查本机服务是否启动，并通过 localhost 或 127.0.0.1 访问。");
    if (iso(config?.ceiling)) day.max=config.ceiling;
    if (!pickedDay && !sessionId && !running && iso(config?.default_as_of)) {
      day.value=config.default_as_of;
      currentDay=day.value;
    }
    if (Array.isArray(config?.universe)) config.universe.forEach(c=>names.set(c.symbol,c.name));
    sync();
  }
  id("check-again").onclick=check;
  check();
})();
