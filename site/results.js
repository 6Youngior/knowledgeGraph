/* Model prose is text; interactive figures are built only from validated tool records. */
(() => {
  "use strict";
  const { el, iso, sourceURL, plot } = window.FinView;
  const list = a => Array.isArray(a) ? a : [];
  const string = (s, max = 240) => typeof s === "string" ? s.trim().slice(0,max) : "";
  const valid = (s, max = 240) => typeof s === "string" && s.trim().length > 0 && s.length <= max;
  const number = n => Number.isFinite(n) && Math.abs(n) <= 1e18;
  const size = (v,n) => Array.isArray(v) && v.length > 0 && v.length <= n;
  const byId = name => document.getElementById(name);
  const button = (cls, label, onClick) => {
    const b = el("button",cls,label);
    b.type = "button";
    b.addEventListener("click",onClick);
    return b;
  };

  // Only typographic Markdown. No raw HTML, links, MDX, images or executable code.
  function inline(host, text) {
    const chunks = text.split(/(\*\*[^*\n]{1,500}\*\*|`[^`\n]{1,500}`)/g);
    for (const [i,chunk] of chunks.entries()) {
      if (i % 2 === 0) host.append(chunk);
      else if (chunk.startsWith("**")) host.append(el("strong","",chunk.slice(2,-2)));
      else host.append(el("code","",chunk.slice(1,-1)));
    }
  }
  function tabulate(headers, rows, title, formatted = false) {
    const pane = el("div","data-scroll");
    pane.tabIndex = 0;
    pane.setAttribute("role","region");
    pane.setAttribute("aria-label",title);
    const table = el("table","study-table");
    const headings = table.createTHead().insertRow();
    for (const h of headers) {
      const th = el("th","",h); th.scope = "col"; headings.append(th);
    }
    const body = table.createTBody();
    for (const values of rows) {
      const row = body.insertRow();
      values.forEach((cell,i) => {
        const td = el(i ? "td" : "th");
        if (!i) td.scope = "row";
        if (formatted) inline(td,cell);
        else td.textContent = cell;
        if (/^[+−\-\d.,%]+$/.test(cell) || /^\d{4}-\d\d-\d\d$/.test(cell)) td.classList.add("numeric");
        row.append(td);
      });
    }
    pane.append(table);
    return pane;
  }
  function prose(text) {
    const host = el("div","research-answer formatted");
    const lines = text.replace(/\r\n?/g,"\n").split("\n");
    const cells = line => line.trim().replace(/^\||\|$/g,"").split("|").map(s=>s.trim());
    let block;
    for (let i=0;i<lines.length;i++) {
      const line = lines[i].trim();
      if (!line) { block = null; continue; }
      if (line.startsWith("```")) {
        const content = [];
        while (++i<lines.length && !lines[i].trim().startsWith("```")) content.push(lines[i]);
        const pre = el("pre");
        pre.append(el("code","",content.join("\n"))); host.append(pre); block = null;
        continue;
      }
      if (line.includes("|") && lines[i+1]?.includes("|")) {
        const cols = cells(line), sep = cells(lines[i+1]);
        if (cols.length <= 16 && sep.length === cols.length && sep.every(c=>/^:?-{2,}:?$/.test(c))) {
          const rows = [];
          i++;
          while (lines[i+1]?.includes("|") && cells(lines[i+1]).length === cols.length) rows.push(cells(lines[++i]));
          host.append(tabulate(cols,rows,"回答中的表格",true)); block = null; continue;
        }
      }
      const heading = line.match(/^#{1,6}\s+(.+)/);
      const bullet = line.match(/^([-*+]\s+|\d+[.)、]\s*)(.+)/);
      if (heading) {
        const h = el("h4"); inline(h,heading[1]); host.append(h); block=null;
      } else if (bullet) {
        const tag = /^\d/.test(bullet[1]) ? "ol" : "ul";
        if (block?.localName !== tag) {
          block = el(tag);
          if (tag==="ol") block.start = Number.parseInt(bullet[1],10) || 1;
          host.append(block);
        }
        const li=el("li"); inline(li,bullet[2]); block.append(li);
      } else {
        const tag = line.startsWith("> ") ? "blockquote" : "p";
        if (block?.localName !== tag) { block=el(tag); host.append(block); }
        else block.append(el("br"));
        inline(block,tag==="p" ? line : line.slice(2));
      }
    }
    return host;
  }

  function goodArtifact(a, day) {
    if (!a || !valid(a.title) || (a.as_of != null && a.as_of !== day)) return false;
    if (a.type === "table") return size(a.columns,18) && a.columns.every(c=>valid(c?.key,90) && valid(c.label)) &&
      size(a.rows,500) && a.rows.every(r=>r && typeof r==="object" && a.columns.every(c=>{
        if (!Object.hasOwn(r,c.key)) return false;
        const v=r[c.key];
        return v==null || number(v) || (typeof v==="string" && v.length<=3000);
      }));
    if (a.type === "graph") {
      if (!size(a.nodes,120) || !size(a.edges,500) ||
        !a.nodes.every(n=>valid(n?.id) && valid(n.label,120) && ["company","business"].includes(n.kind))) return false;
      const kinds=new Map(a.nodes.map(n=>[n.id,n.kind]));
      return kinds.size===a.nodes.length && a.edges.every(e=>kinds.get(e?.source)==="company" && kinds.get(e?.target)==="business");
    }
    return ["line","bar"].includes(a.type) && size(a.labels,512) && a.labels.every(c=>valid(c,120)) &&
      size(a.series,12) && a.series.every(s=>valid(s?.name,120) && list(s.values).length===a.labels.length &&
        s.values.every(v=>v===null || (number(v) && (v===0 || Math.abs(v)>=1e-10))));
  }
  function amount(v,unit) {
    if (v==null || v==="") return "—";
    if (unit==="元" && /^-?\d+(?:\.\d+)?$/.test(String(v))) {
      const [yuan,cents] = String(v).split(".");
      return yuan.replace(/\B(?=(\d{3})+(?!\d))/g,",") + (cents ? "." + cents : "");
    }
    if (number(v) && ["%","百分点","pp"].includes(unit)) return v.toFixed(2);
    return String(v);
  }
  function table(a) {
    const cols=a.columns.map(c=>c.label + (string(c.unit,16) ? "（"+string(c.unit,16)+"）" : ""));
    return tabulate(cols,a.rows.map(row=>a.columns.map(c=>amount(row[c.key],c.unit))),a.title);
  }
  const industryHosts = new Set(["static.cninfo.com.cn","www.hkexnews.hk","www1.hkexnews.hk","www.huaweicloud.com",
    "seed.bytedance.com","huggingface.co","www.alibabagroup.com","static.www.tencent.com","www.sse.com.cn",
    "www.minimax.cn","z.ai","www.mthreads.com","cloud.baidu.com","api-docs.deepseek.com"]);
  function industryURL(row,day) {
    if (!/^industry:[0-9a-f]{24}$/.test(row?.evidence_id || "") || !iso(day) || !iso(row.available_at) ||
        row.available_at>day || !["exchange_filing","first_party_page"].includes(row.source_kind) ||
        typeof row.url!=="string") return "";
    let url;
    try { url=new URL(row.url); } catch { return ""; }
    if (url.protocol!=="https:" || !industryHosts.has(url.host) || url.username || url.password) return "";
    if (Number.isInteger(row.page) && row.page>0 && /\.pdf$/i.test(url.pathname)) url.hash="page="+row.page;
    return url.href;
  }
  function sources(entries,day) {
    const out=[], keys = new Set();
    for (const row of list(entries).slice(0,120)) {
      const href=sourceURL(row,day)||industryURL(row,day);
      const quote=string(row?.quote,1600).replace(/\s+/g," ");
      const key=href+"\n"+quote;
      if (!href || keys.has(key)) continue;
      keys.add(key);
      out.push({url:href,page:row.page,title:string(row.title)||"原始公告",date:row.available_at,symbol:string(row.symbol,16),industry:Boolean(row.evidence_id),published:iso(row.published_on) ? row.published_on : "",
        meaning:string(row.meaning,180),kind:string(row.report_type,40),quote});
    }
    return out;
  }
  function sourceList(entries,focus) {
    const block=el("section","source-book");
    block.append(el("h4","","原文与页码 · "+entries.length));
    const data = entries.map((s,i)=>{
      const item = el("details","report-ref");
      const label = el("summary");
      const page=Number.isInteger(s.page)&&s.page>0 ? "第 "+s.page+" 页" : "";
      label.append(el("span","",String(i+1).padStart(2,"0")),
        el("b","",(s.symbol ? s.symbol+" · " : "")+s.title),el("small","",page || "网页"));
      const src = el("a","",(s.industry ? new URL(s.url).hostname : "巨潮资讯")+" · "+s.date+" · 打开"+(page||"原文")+" ↗");
      src.href=s.url; src.target="_blank"; src.rel="noreferrer noopener";
      item.append(label);
      if (s.quote) item.append(el("blockquote","",s.quote));
      if (s.meaning) item.append(el("p","origin-note",s.meaning));
      if (s.published && s.published!==s.date)
        item.append(el("p","origin-note",s.kind+" · 公告 "+s.published+" · 自 "+s.date+" 起可查"));
      item.append(src);
      block.append(item);
      return item;
    });
    if (data.length) data[0].open=true;
    focus.open=(symbol,page)=>{
      const idx=entries.findIndex(x=>x.symbol===symbol && x.page===page);
      if (idx<0) return;
      const item=data[idx]; item.open=true;
      item.querySelector("summary").focus({preventScroll:true});
      item.scrollIntoView({block:"nearest"});
    };
    return block;
  }

  // Business-first fan chart. Selecting a company highlights all its disclosed lines.
  function graph(a,entries,focus) {
    const companies=a.nodes.filter(n=>n.kind==="company"), products=a.nodes.filter(n=>n.kind==="business");
    const shell=el("div","graph-inspector");
    const controls=el("div","issuer-filter");
    const map=el("div","business-map");
    const explain=el("p","origin-note");
    function selected(id) {
      controls.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.id===id)));
      map.replaceChildren();
      let count=0;
      for (const product of products) {
        const edges=a.edges.filter(e=>e.target===product.id);
        if (id && !edges.some(e=>e.source===id)) continue;
        count++;
        const line=el("div","business-lane"), group=el("div","issuer-set");
        const subject=el("div","business-name",product.label);
        for (const e of edges) {
          const co=companies.find(x=>x.id===e.source);
          const symbol=e.source.replace(/^company:/,"");
          const page=Number(string(e.label).match(/^第\s*(\d+)\s*页$/)?.[1]);
          const found=entries.filter(x=>x.symbol===symbol && x.page===page);
          const card=found.length===1 ? button("issuer-link",co.label,()=>focus.open(symbol,page)) : el("span","issuer-link",co.label);
          if (id===e.source) card.classList.add("chosen");
          if (string(e.label)) card.append(el("small","",string(e.label,40)+(found.length===1?" ↓":"")));
          group.append(card);
        }
        line.append(subject,group);
        map.append(line);
      }
      explain.textContent="当前 "+count+" 项业务 · 线条只表示公司披露过这项业务。";
    }
    for (const co of [{id:"",label:"全部"},...companies]) {
      const opt=button("",co.label,()=>selected(co.id));
      opt.dataset.id=co.id; controls.append(opt);
    }
    shell.append(controls,map,explain);
    selected("");
    return shell;
  }

  function chart(a,observers) {
    const box=el("div","inspect-chart");
    const legend=el("div","ink-legend");
    const host=el("div","ink-chart");
    const show=new Set(a.series.map((_,i)=>i));
    const unit=string(a.unit,12);
    const draw=()=>{
      if (!host.isConnected || !host.clientWidth) return;
      const visible=a.series.map((s,ink)=>({...s,ink})).filter(s=>show.has(s.ink));
      plot(host,{...a,unit,series:visible,format:v=>v===null ? "缺失" : amount(v,unit)+unit});
    };
    const renderLabels=()=>{
      legend.querySelectorAll("button").forEach((b,i)=>{
        b.setAttribute("aria-pressed",String(show.has(i)));
        b.setAttribute("aria-disabled",String(show.size===1 && show.has(i)));
      });
    };
    a.series.forEach((series,i)=>{
      const b=button("",series.name,()=>{
        if (show.has(i) && show.size===1) return;
        if (show.has(i)) show.delete(i); else show.add(i);
        renderLabels(); draw();
      });
      const line=el("i"); line.dataset.ink=String(i%6); b.prepend(line); legend.append(b);
    });
    renderLabels();
    const details=el("details","chart-data");
    details.append(el("summary","","查看数据 · "+a.labels.length+" 行"),
      tabulate(["项目"+(unit?"（"+unit+"）":""),...a.series.map(s=>s.name)],
        a.labels.map((label,i)=>[label,...a.series.map(s=>s.values[i]==null?"—":String(s.values[i]))]),a.title));
    box.append(legend,host,details);
    if ("ResizeObserver" in window) {
      const observer=new ResizeObserver(draw); observer.observe(host); observers.push(observer);
    }
    requestAnimationFrame(draw);
    return box;
  }
  const artifactLabels={line:"走势",bar:"对比",table:"数据",graph:"图谱"};
  const observers=[];
  function clear() {
    observers.splice(0).forEach(o=>o.disconnect());
    const area=byId("tool-folio");
    area.replaceChildren(); area.hidden=true;
    byId("dossier").hidden=false;
  }
  function snapshot(payload,day) {
    const items=list(payload.artifacts).slice(0,28);
    const artifacts=items.filter(x=>goodArtifact(x,day));
    const entries=sources(payload.evidence,day);
    const warnings=list(payload.warnings).slice(0,12).map(s=>string(s,650)).filter(Boolean);
    if (items.length!==artifacts.length) warnings.push("个别图表缺少有效记录或研究日不符，未展示。");
    return {artifacts,entries,warnings,day};
  }
  function open(view,request,partial=false) {
    clear();
    const area=byId("tool-folio");
    const {entries,artifacts,day}=view;
    const head=el("div","folio-bar");
    const back=button("back-to-case","← 归档案例",()=>{
      clear(); byId("folio-case").focus({preventScroll:true});
    });
    head.append(el("b","",(partial?"已查证部分":"研究底稿")+" · "+day),back);
    const content=el("div","folio-scroll");
    content.tabIndex=0;
    content.setAttribute("aria-label","本轮研究数据与来源");
    const requestTitle=el("p","folio-question", request.length>120?request.slice(0,120)+"…":request);
    content.append(requestTitle);
    const focus={};
    const references=sourceList(entries,focus);
    for (const a of artifacts) {
      const figure=el("figure","artifact");
      const caption=el("figcaption");
      caption.append(el("span","",artifactLabels[a.type]),el("b","",a.title));
      const visual=a.type==="table" ? table(a) : a.type==="graph" ? graph(a,entries,focus) : chart(a,observers);
      figure.append(caption,visual);
      if (string(a.source)) figure.append(el("p","origin-note",string(a.source,500)));
      content.append(figure);
    }
    if (entries.length) content.append(references);
    if (!artifacts.length && !entries.length) content.append(el("p","origin-note","本轮没有可展示的图表或财报原文。"));
    area.append(head,content);
    byId("dossier").hidden=true;
    area.hidden=false;
  }
  window.FinResults = Object.freeze({ prose, snapshot, open, clear, button });
})();
