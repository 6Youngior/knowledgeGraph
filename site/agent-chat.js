// Only the model endpoint can create an Agent reply. Local lookups belong to /#agent.
(() => {
  "use strict";
  const { el, iso }=window.FinView;
  const { button, clear, open, inlineAnswer, snapshot }=window.FinResults;
  const id=name=>document.getElementById(name);
  const form=id("chat-form"), day=id("chat-as-of"), question=id("chat-question");
  const transcript=id("chat-transcript"), viewport=id("chat-viewport"), empty=id("chat-empty");
  const submit=id("chat-send"), stop=id("chat-stop"), feedback=id("chat-feedback");
  const index=id("turn-list"), latest=id("to-latest"), subject=id("chat-context");
  const examples=[...document.querySelectorAll("[data-chat-question]")];
  const names=new Map(), inlineCharts=[];
  let enabled=false, running, context, currentDay=day.value, history=[];
  const validDay=()=>iso(day.value) && day.validity.valid;

  function sync() {
    const busy=Boolean(running);
    day.disabled=id("chat-clear").disabled=busy;
    question.disabled=busy || !enabled;
    submit.hidden=busy;
    submit.disabled=busy || !enabled || !validDay() || !question.value.trim();
    stop.hidden=!busy;
    examples.forEach(b=>b.disabled=busy || !enabled);
    id("chat-history").hidden=!transcript.childElementCount;
    transcript.querySelectorAll(".retry-request").forEach(b=>b.disabled=busy);
    question.placeholder=history.length ? "继续追问，或换一个研究对象…" : "问一家公司的业务、财报或五日预测…";
    question.style.height="auto";
    question.style.height=question.scrollHeight+"px";
    const stocks=context?.as_of===day.value && context.stocks;
    subject.hidden=!Array.isArray(stocks) || !stocks.length;
    subject.textContent=subject.hidden ? "" : "当前对象："+stocks.map(s=>names.get(s)||s).join("、");
    subject.title=subject.textContent;
  }
  function reset() {
    clear();
    inlineCharts.splice(0).forEach(observer=>observer.disconnect());
    currentDay=day.value;
    history=[]; context=undefined;
    index.querySelector("ol").replaceChildren();
    transcript.replaceChildren();
    latest.hidden=true;
    empty.hidden=false;
    feedback.textContent="";
    sync();
  }
  function focusInput() { question.focus({preventScroll:true}); }
  function reveal(row) {
    requestAnimationFrame(()=>{
      if (!row.isConnected) return;
      viewport.scrollTop+=row.getBoundingClientRect().top-viewport.getBoundingClientRect().top;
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
      tools.forEach(t=>steps.append(el("li","",(t?.name||"工具")+(t?.ok===true?" · 成功":" · 未完成"))));
      trace.append(el("summary","","工具调用 "+succeeded+"/"+tools.length+" 成功 · "+body.as_of),steps);
      row.querySelector("h3").after(trace);
    }
    view.warnings.forEach(text=>row.append(el("p","turn-warning",text)));
    const actions=el("div","turn-actions");
    if (view.entries.length || view.artifacts.length) {
      const show=button("open-results","完整底稿 ↗",()=>{
        open(view,body.messages.at(-1).content,partial,show);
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
  function request(text) {
    const recent=history.slice(-8);
    while (recent.length && recent.reduce((n,item)=>n+item.content.length,text.length)>15500)
      recent.splice(0,2);
    const body={as_of:day.value,messages:[...recent,{role:"user",content:text}]};
    if (context?.as_of===day.value) body.research_context=context;
    return body;
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    const text=question.value.trim();
    if (!enabled || running || !text || !validDay()) return;
    if (day.value!==currentDay) reset();
    const body=request(text);
    const controller=new AbortController();
    running=controller;
    clear();
    const user=turn("user","你",el("p","research-answer",text));
    const pending=el("p","pending-note","正在等待模型返回…");
    transcript.append(pending);
    question.value="";
    feedback.textContent="";
    sync();
    user.querySelector("h3").focus({preventScroll:true});
    reveal(user);
    const started=Date.now();
    const interval=setInterval(()=>{
      pending.textContent="正在等待模型返回 · "+Math.floor((Date.now()-started)/1000)+" 秒";
    },1000);
    const timer=setTimeout(()=>controller.abort("timeout"),180000);
    let result;
    try {
      const response=await fetch("/api/research/chat",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:controller.signal,
      });
      const data=await response.json().catch(()=>null);
      if (controller.signal.aborted) throw Error();
      if (!response.ok) {
        if (data?.partial?.as_of===body.as_of) render(data.partial,body,true);
        const detail=typeof data?.detail==="string" ? data.detail.slice(0,520) : "研究请求未完成（"+response.status+"）。";
        throw new Error(detail,{cause:"display"});
      }
      if (!data || (data.as_of!=null && data.as_of!==body.as_of) ||
          typeof data.answer!=="string" || !data.answer.trim())
        throw new Error("未收到当前研究日的有效回答。",{cause:"display"});
      result=render(data,body);
      history=[...body.messages,{role:"assistant",content:data.answer.slice(0,5900)}];
      if (data.research_context?.as_of===body.as_of) context=data.research_context;
    } catch (error) {
      question.value=text;
      const warning=controller.signal.aborted ?
        (controller.signal.reason==="timeout"?"请求等待超时。":"已停止等待，已发出的请求可能仍在运行。") :
        error.cause==="display" ? error.message : "未能读取研究结果，请检查服务是否连接。";
      result=turn("failure","本轮未完成",el("p","turn-warning",warning));
      result.append(button("retry-request","重试原问题",()=>{
        if (running) return;
        if (question.value.trim()!==text) {
          feedback.textContent="已保留当前草稿，请确认后再发送。"; return;
        }
        form.requestSubmit();
      }));
      feedback.textContent="问题已保留，未写入模型对话历史。";
    } finally {
      clearInterval(interval); clearTimeout(timer); pending.remove();
      const stillHere=user.contains(document.activeElement) || document.activeElement===stop;
      running=undefined; sync();
      if (stillHere && result) {
        result.querySelector("h3").focus({preventScroll:true});
        if (user.getBoundingClientRect().bottom>=viewport.getBoundingClientRect().top)
          reveal(user.offsetHeight<=viewport.clientHeight*.4 ? user : result);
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
  day.oninput=sync;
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
  id("chat-history").onclick=()=>index.showModal();
  id("dismiss-list").onclick=()=>index.close();
  latest.onclick=()=>{ viewport.scrollTop=viewport.scrollHeight; focusInput(); };
  const update=()=>{ latest.hidden=!empty.hidden || viewport.scrollHeight-viewport.scrollTop-viewport.clientHeight<100; };
  viewport.addEventListener("scroll",update,{passive:true});
  new ResizeObserver(update).observe(transcript);
  async function check() {
    const again=id("check-again");
    again.disabled=true;
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),12000);
    let config;
    try {
      const response=await fetch("/api/research/chat/status",{cache:"no-store",signal:controller.signal});
      if (response.ok) config=await response.json();
    } catch { /* A broken connection is distinct from a missing model. */ }
    finally { clearTimeout(timer); again.disabled=false; }
    enabled=config?.available===true;
    id("chat-setup").hidden=enabled;
    id("conversation").hidden=document.querySelector(".notebook").hidden=!enabled;
    if (!enabled) {
      id("setup-heading").textContent=config ? "模型对话尚未启用" : "无法连接对话服务";
      id("setup-reason").textContent=config?.reason || "请检查本机服务是否启动，并通过 localhost 或 127.0.0.1 访问。";
      id("setup-actions").hidden=false;
      document.querySelector(".skip-link").href="#chat-setup";
      return;
    }
    document.querySelector(".skip-link").href="#conversation";
    if (Array.isArray(config.universe)) config.universe.forEach(c=>names.set(c.symbol,c.name));
    sync();
  }
  id("check-again").onclick=check;
  check();
})();
