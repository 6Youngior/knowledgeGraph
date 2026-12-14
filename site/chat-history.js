(() => {
  "use strict";
  const { el, iso } = window.FinView;
  const dialog = document.getElementById("chat-history-dialog");
  const list = document.getElementById("chat-history-list");
  const status = document.getElementById("chat-history-status");
  const search = document.getElementById("chat-history-search");
  const draftKey = "fingraph.research-drafts.v1";
  let drafts;
  const key = "fingraph.research-conversations.v1";
  const maxSessions = 12, maxTurns = 16, maxSize = 1_500_000;
  let database, unsaved;
  const clock = new Intl.DateTimeFormat("zh-CN", {
    year:"numeric", month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit", hourCycle:"h23",
  });

  function validSession(session) {
    return typeof session?.id === "string" && typeof session.revision === "string" &&
      typeof session.title === "string" && iso(session.day) &&
      (session.mode === "archive" || session.mode === "model") &&
      Array.isArray(session.turns) && session.turns.length > 0 && session.turns.length <= maxTurns &&
      session.turns.every(turn => {
        const req = turn?.req, payload = turn?.payload;
        return typeof req?.label === "string" && req.body?.as_of === session.day &&
          payload?.as_of === session.day && (req.inspect === true ? typeof req.body.tool === "string" :
            req.inspect === false && typeof payload.answer === "string");
      });
  }

  function decode(raw) {
    if (!raw || raw.length > maxSize) return [];
    let sessions;
    try { sessions = JSON.parse(raw); }
    catch { return []; }
    return Array.isArray(sessions) ? sessions.filter(validSession).slice(0, maxSessions) : [];
  }

  function sessionId() {
    return window.crypto?.randomUUID?.() ?? (Date.now().toString(36)+"-"+Math.random().toString(36).slice(2));
  }

  function draft(id,value) {
    if (!drafts) {
      try { drafts=new Map(JSON.parse(sessionStorage.getItem(draftKey) || "[]")); }
      catch { drafts=new Map(); }
    }
    if (value===undefined) return String(drafts.get(id)??"").slice(0,1500);
    drafts.delete(id);
    if (value) drafts.set(id,value.slice(0,1500));
    while (drafts.size>16) drafts.delete(drafts.keys().next().value);
    try { sessionStorage.setItem(draftKey,JSON.stringify([...drafts])); }
    catch { /* The current tab can still retain drafts in memory. */ }
  }

  function archiveDatabase() {
    database ??= new Promise(resolve=>{
      let request;
      try { request=window.indexedDB?.open("fingraph-research",1); }
      catch { resolve(null); return; }
      if (!request) { resolve(null); return; }
      let done=false;
      const finish=db=>{
        if (done) { db?.close(); return; }
        done=true;
        clearTimeout(timer);
        resolve(db);
      };
      const timer=setTimeout(()=>finish(null),1200);
      request.onupgradeneeded=()=>request.result.createObjectStore("history");
      request.onerror=request.onblocked=()=>finish(null);
      request.onsuccess=()=>{
        const db=request.result;
        db.onversionchange=()=>{ db.close(); database=undefined; };
        finish(db);
      };
    });
    return database;
  }

  function archiveValue(db,value) {
    return new Promise((resolve,reject)=>{
      const writing=value!==undefined;
      const transaction=db.transaction("history",writing?"readwrite":"readonly");
      const store=transaction.objectStore("history");
      const request=writing?store.put(value,key):store.get(key);
      const timeout=setTimeout(()=>{
        try { transaction.abort(); }
        catch { reject(Error("历史会话存储超时")); }
      },1800);
      transaction.oncomplete=()=>{ clearTimeout(timeout); resolve(request.result); };
      transaction.onabort=()=>{ clearTimeout(timeout); reject(transaction.error); };
    });
  }

  async function read() {
    const db=await archiveDatabase();
    if (db) {
      try {
        const stored=await archiveValue(db);
        if (typeof stored==="string") return {db,recovery:true,sessions:unsaved ?? decode(stored)};
      } catch { /* The usual browser storage may still be available. */ }
    }
    try {
      return {db,recovery:false,sessions:unsaved ?? decode(localStorage.getItem(key))};
    } catch {
      return {db,recovery:true,sessions:unsaved ?? []};
    }
  }

  async function persist(state,sessions) {
    const data=JSON.stringify(sessions);
    if (data.length>maxSize) return false;
    if (!state.recovery) {
      try {
        localStorage.setItem(key,data);
        unsaved=undefined;
        return true;
      } catch { /* Some previews deny localStorage or reach its quota. */ }
    }
    if (state.db) {
      try {
        await archiveValue(state.db,data);
        unsaved=undefined;
        try { localStorage.removeItem(key); }
        catch { /* The recovered copy is authoritative when older storage cannot be opened. */ }
        return true;
      } catch { /* Keep the current visit usable if both stores are unavailable. */ }
    }
    return false;
  }

  async function save(previous, turn, {context, mode, title, startedAt}) {
    const state=await read();
    const session = {
      id: previous?.id ?? sessionId(),
      revision: sessionId(),
      title: state.sessions.find(s=>s.id===previous?.id)?.title ?? previous?.title ?? title.replace(/\s+/g, " ").slice(0, 72),
      day: turn.payload.as_of,
      startedAt: previous ? previous.startedAt : startedAt,
      mode,
      context,
      turns: [...(previous?.turns ?? []), turn].slice(-maxTurns),
    };
    // A conversation resumed or removed in another tab has its own history.
    if (previous && !state.sessions.some(s => s.id === previous.id && s.revision === previous.revision)) {
      session.id = sessionId();
    }
    while (session.turns.length > 1 && JSON.stringify([session]).length > maxSize) session.turns.shift();
    const latest = [session, ...state.sessions.filter(s => s.id !== session.id)].slice(0, maxSessions);
    while (latest.length > 1 && JSON.stringify(latest).length > maxSize) latest.pop();
    const saved=await persist(state,latest);
    if (!saved) unsaved=latest;
    return {session,saved};
  }

  function sessionTime(timestamp) {
    const date = new Date(timestamp);
    if (!Number.isFinite(timestamp) || !Number.isFinite(date.getTime())) {
      return el("span", "", "会话时间未记录");
    }
    const label = el("time", "", "会话发起 " + clock.format(date));
    label.dateTime = date.toISOString();
    return label;
  }

  function open(active, onRestore, onDelete, canView=()=>true) {
    let sessions=[];
    function renderList() {
      list.replaceChildren();
      const query=search.value.trim().toLocaleLowerCase();
      const filtered=sessions.filter(session=>!query || [session.title,session.day,
        ...session.turns.flatMap(({req,payload})=>[req.label,payload.answer,
          ...((Array.isArray(payload.evidence)?payload.evidence:[]).map(source=>source?.symbol))])
      ].some(value=>String(value??"").toLocaleLowerCase().includes(query)));
      status.textContent=unsaved ? "本页可查看 "+sessions.length+" 个会话，暂存的改动在刷新后会丢失。" :
        "已保存 "+sessions.length+" 个会话。";
      if (query) status.textContent+=" 匹配 "+filtered.length+" 个。";
      else if (!sessions.length && !unsaved) status.textContent += " 完成一次提问或查证后，就能从这里找回。";
      for (const session of filtered) {
        const row = el("li");
        const restore = el("button", "history-open");
        restore.type = "button";
        restore.append(document.createTextNode(session.title), sessionTime(session.startedAt),
          el("span", "", "研究日 " + session.day + " · " + session.turns.length + " 轮"));
        const model=session.turns.find(turn=>!turn.req.inspect)?.payload.model_label;
        if (model) restore.append(el("span", "", model));
        if (active === session.id) restore.setAttribute("aria-current", "true");
        restore.onclick = () => {
          try { if (onRestore(session)) dialog.close(); }
          catch { status.textContent = "这条会话记录无法恢复。"; }
        };
        const remove = el("button", "history-delete", "删除");
        remove.type = "button";
        remove.setAttribute("aria-label", "删除会话 " + session.title);
        remove.onclick = async () => {
          if (!confirm("删除这个会话及本地保存的底稿？")) return;
          try {
            const state=await read();
            const remaining=state.sessions.filter(s=>s.id!==session.id);
            if (!await persist(state,remaining)) {
              if (!unsaved) throw Error("无法删除会话");
              unsaved=remaining;
            }
            draft(session.id,"");
            onDelete(session.id);
            await show();
            document.getElementById("close-chat-history").focus();
          } catch {
            status.textContent = "无法删除会话，请检查浏览器存储。";
          }
        };
        const report = el("button", "history-report", "生成报告");
        report.type = "button";
        report.setAttribute("aria-label", "生成报告 " + session.title);
        report.onclick = () => {
          try { window.FinChatReport.openSession(session); }
          catch { status.textContent = "这条会话暂时无法生成报告。"; }
        };
        const actions=el("div","history-actions");
        const rename=el("button","history-rename","改名");
        rename.type="button";
        rename.setAttribute("aria-label","改名 "+session.title);
        rename.onclick=()=>nameSession(session,show);
        actions.append(report,rename,remove);
        row.append(restore,actions);
        list.append(row);
      }
    }
    async function show() {
      status.textContent = "正在读取会话…";
      try {
        // Apply the server's research ceiling before listing, searching or
        // exporting. Keep later records in storage for a future unrestricted visit.
        sessions=(await read()).sessions.filter(canView);
        if (dialog.open) renderList();
      } catch {
        status.textContent = "无法读取本地会话，请检查浏览器存储。";
      }
    }
    search.value="";
    search.oninput=renderList;
    list.replaceChildren();
    dialog.showModal();
    show();
  }

  const nameDialog=document.getElementById("rename-history-dialog");
  document.getElementById("cancel-history-rename").onclick=()=>nameDialog.close();
  function nameSession(session,refresh) {
    const input=document.getElementById("history-name");
    const form=document.getElementById("rename-history-form");
    const feedback=document.getElementById("history-rename-status");
    const submit=form.querySelector('[type="submit"]');
    input.value=session.title;
    feedback.textContent="";
    form.onsubmit=async event=>{
      event.preventDefault();
      const title=input.value.trim();
      if (!title) { feedback.textContent="请输入会话名称。"; return; }
      submit.disabled=true;
      try {
        const state=await read();
        if (!state.sessions.some(row=>row.id===session.id)) throw Error();
        const next=state.sessions.map(row=>row.id===session.id?{...row,title}:row);
        if (!await persist(state,next)) throw Error();
        nameDialog.close();
        await refresh();
        search.focus();
      } catch { feedback.textContent="无法保存会话名称。"; }
      finally { submit.disabled=false; }
    };
    nameDialog.showModal();
    input.select();
  }

  document.getElementById("close-chat-history").onclick = () => dialog.close();
  window.FinChatHistory = Object.freeze({save, open, draft});
})();
