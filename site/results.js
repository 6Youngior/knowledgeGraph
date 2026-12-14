/* Model prose is sanitized separately; figures are built only from validated tool records. */
(() => {
  "use strict";
  const { el, iso, sourceURL, plot, seriesColor } = window.FinView;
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

  function tabulate(headers, rows, title) {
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
        td.textContent = cell;
        if (/^[+−\-\d.,%]+$/.test(cell) || /^\d{4}-\d\d-\d\d$/.test(cell)) td.classList.add("numeric");
        row.append(td);
      });
    }
    pane.append(table);
    return pane;
  }
  function prose(text) {
    return window.FinMarkdown?.render(text) ?? el("p","research-answer",text);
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
        s.values.every(v=>v===null || (number(v) && (v===0 || Math.abs(v)>=1e-10)))) &&
      a.series.some(s=>s.values.some(number));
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
  function table(a,day) {
    const cols=a.columns.map(c=>c.label + (string(c.unit,16) ? "（"+string(c.unit,16)+"）" : ""));
    const pane=tabulate(cols,a.rows.map(row=>a.columns.map(c=>amount(row[c.key],c.unit))),a.title);
    const keys=a.columns.map(c=>c.key).join(",");
    const ranking=keys==="rank,name,graph_5d_pct,price_volume_5d_pct,baseline_rank,page";
    if (workspace && (ranking || keys==="name,graph_5d_pct,price_volume_5d_pct,delta")) {
      pane.classList.add(ranking?"forecast-ranking":"forecast-delta");
      pane.querySelectorAll("thead th").forEach((th,i)=>{
        const {label,unit}=a.columns[i];
        if (unit) th.replaceChildren(label,el("span","",unit));
        else if (ranking && a.columns[i].key==="baseline_rank") th.replaceChildren("仅量价",el("span","","名次"));
      });
    }
    if (workspace) enhanceTable(pane,a,cols,day);
    return pane;
  }
  function enhanceTable(pane,artifact,headers,day) {
    const body=pane.querySelector("tbody");
    const rows=[...body.rows].map((node,index)=>({node,data:artifact.rows[index],index}));
    let ordered=rows, active, direction;
    const labels=pane.querySelectorAll("thead th");
    labels.forEach((heading,index)=>{
      const {key,label}=artifact.columns[index];
      if (rows.length<2 || !rows.some(row=>number(row.data[key])) ||
          rows.some(row=>row.data[key]!=null && !number(row.data[key]))) return;
      const control=button("sort-result","",()=>{
        direction=active===index && direction==="descending"?"ascending":"descending";
        active=index;
        const sign=direction==="ascending"?1:-1;
        ordered=[...rows].sort((a,b)=>{
          const x=a.data[key], y=b.data[key];
          if (x==null || y==null) return Number(x==null)-Number(y==null) || a.index-b.index;
          return sign*(x-y) || a.index-b.index;
        });
        body.append(...ordered.map(row=>row.node));
        labels.forEach(th=>th.removeAttribute("aria-sort"));
        heading.setAttribute("aria-sort",direction);
      });
      control.setAttribute("aria-label","按"+label+"排序");
      control.append(...heading.childNodes);
      heading.append(control);
    });
    const cell=value=>{
      const cleaned=String(value??"").replace(/[\t\r\n]+/g," ");
      return typeof value==="string" && /^[=+@-]/.test(cleaned.trimStart())?"'"+cleaned:cleaned;
    };
    const toolbar=el("div","table-tools");
    const copy=button("copy-result-table","复制数据表",async()=>{
      const text=[
        ["研究日",day], ["数据表",artifact.title], headers,
        ...ordered.map(row=>artifact.columns.map(column=>row.data[column.key])),
      ].map(row=>row.map(cell).join("\t")).join("\n");
      try {
        await navigator.clipboard.writeText(text);
        copy.textContent="已复制数据表";
      } catch {
        const url=URL.createObjectURL(new Blob(["\uFEFF",text],{type:"text/tab-separated-values;charset=utf-8"}));
        const link=el("a");
        link.href=url;
        link.download="研究数据-"+day+".tsv";
        toolbar.append(link);
        link.click();
        link.remove();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
        copy.textContent="已下载数据表";
      }
      setTimeout(()=>copy.textContent="复制数据表",1800);
    });
    toolbar.append(copy);
    pane.prepend(toolbar);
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
  // market_events has its own dated record shape, distinct from industry:…
  // entries. Only permit the audited origins for that kind of event.
  const releaseHosts=new Set(["z.ai","www.mthreads.com","www.minimax.io","www.ithome.com","www.bjnews.com.cn"]);
  function eventURL(row,day) {
    if (!iso(day) || !iso(row.day) || row.day!==row.available_at || row.day>day ||
        !valid(row.url,1500) || !valid(row.id)) return "";
    let url;
    try { url=new URL(row.url); } catch { return ""; }
    if (url.protocol!=="https:" || url.username || url.password) return "";
    if (row.kind==="政策" && row.id==="policy:"+row.day && url.host==="www.miit.gov.cn") return url.href;
    if (row.kind==="技术" && /^event:[a-z0-9-]+$/i.test(row.id) && releaseHosts.has(url.host)) return url.href;
    return "";
  }
  const relations=new Map(Object.entries({
    SUPPLIES:"供需", COMPETES_WITH:"竞争对手", QUALIFIED:"入围或定点", BID_WON:"项目中标",
    PARTNERS_WITH:"合作", VALIDATED_BY:"验证或适配", ADOPTED_BY:"方案采用", PEER:"披露同行"
  }));
  function relationNote(row) {
    if (!relations.has(row.type) || !valid(row.source_name) || !valid(row.target_name)) return "";
    const label=row.type==="SUPPLIES" ? "供需："+row.source_name+" → "+row.target_name :
      [row.source_name,relations.get(row.type),row.target_name].join(" · ");
    const basis=row.basis==="rank" ? "前五名表" : row.basis==="related" ? "关联交易表" : "";
    const caveat=row.confidence==="low" || basis ? "。"+basis+"自动提取，置信度低，不能据此判断持续供货。" : "";
    return label+(valid(row.product) ? "（"+row.product+"）" : "")+caveat;
  }
  function sources(entries,day) {
    const out=[], keys = new Set();
    for (const row of list(entries).slice(0,120)) {
      if (!row || (iso(row.published_on) && row.published_on>day) || (iso(row.day) && row.day>day)) continue;
      // Some technology tests provide a page only through the exchange PDF's fragment.
      const page=row.page ?? (row.kind==="技术" && /^test:/.test(row.id) ?
        Number(string(row.url,1500).match(/#page=(\d+)$/)?.[1]) : undefined);
      const href=sourceURL({...row,page},day)||industryURL(row,day)||eventURL(row,day);
      if (!href) continue;
      const quote=string(row.quote,1600).replace(/\s+/g," ");
      const relation=relationNote(row);
      const key=[href,quote,relation].join("\n");
      if (keys.has(key)) continue;
      keys.add(key);
      const host=new URL(href).hostname;
      const origin=host==="static.cninfo.com.cn" ? "巨潮资讯" : host;
      const summary=quote ? "" : string(row.summary,800);
      out.push({url:href,page,title:string(row.title)||"原始公告",date:row.available_at,
        symbol:string(row.symbol,16),published:iso(row.published_on) ? row.published_on : "",
        meaning:string(row.meaning,180),kind:string(row.report_type,40),quote,summary,relation,origin});
    }
    return out;
  }
  function sourceList(entries,focus) {
    const block=el("section","source-book");
    block.append(el("h4","",(entries.some(s=>!s.page)?"资料来源":"原文与页码")+" · "+entries.length));
    const data = entries.map((s,i)=>{
      const item = el("details","report-ref");
      const label = el("summary");
      const page=Number.isInteger(s.page)&&s.page>0 ? "第 "+s.page+" 页" : "";
      label.append(el("span","",String(i+1).padStart(2,"0")),
        el("b","",(s.symbol ? s.symbol+" · " : "")+s.title),el("small","",page || "网页"));
      const src = el("a","",s.origin+" · "+s.date+" · 打开"+(page||"原文")+" ↗");
      src.href=s.url; src.target="_blank"; src.rel="noreferrer noopener";
      item.append(label);
      if (s.relation) item.append(el("p","origin-note",s.relation));
      if (s.quote) item.append(el("blockquote","",s.quote));
      if (s.summary) item.append(el("p","origin-note","摘要："+s.summary));
      if (s.meaning) item.append(el("p","origin-note",s.meaning));
      if (s.published && s.published!==s.date)
        item.append(el("p","origin-note",s.kind+" · 公告 "+s.published+" · 自 "+s.date+" 起可查"));
      item.append(src);
      block.append(item);
      return item;
    });
    if (data.length) data[0].open=true;
    focus.entry=index=>{
      const item=data[index];
      if (!item) return;
      item.open=true;
      item.querySelector("summary").focus({preventScroll:true});
      item.scrollIntoView({block:"nearest"});
    };
    focus.open=(symbol,page)=>focus.entry(entries.findIndex(x=>x.symbol===symbol && x.page===page));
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
    const format=v=>v===null ? "缺失" : amount(v,unit)+unit;
    // In chat the readout lives outside the plot, so tapping a point never
    // hides it under a tooltip. The accessible slider also announces the data.
    const cursor=el("span","ink-cursor");
    const readings=[];
    function inspect(i) {
      cursor.textContent=a.labels[i];
      readings.forEach((node,k)=>{
        node.textContent=show.has(k) ? format(a.series[k].values[i]) : "—";
      });
    }
    const draw=()=>{
      if (!host.isConnected || !host.clientWidth) return;
      const visible=a.series.map((s,ink)=>({...s,ink})).filter(s=>show.has(s.ink));
      if (workspace && !visible.some(s=>s.values.some(number))) inspect(a.labels.length-1);
      plot(host,{title:a.title,type:a.type,labels:a.labels,unit,series:visible,format,
        onInspect:workspace ? inspect : undefined});
    };
    const renderLabels=()=>{
      legend.querySelectorAll("button").forEach((b,i)=>{
        b.setAttribute("aria-pressed",String(show.has(i)));
        b.setAttribute("aria-disabled",String(show.size===1 && show.has(i)));
      });
    };
    // The archive compares price + *volume*; live estimates only have closes.
    // Group actual pairs without assigning a method to an unrelated series.
    const pairs=workspace && a.type==="line" && a.series.length%2===0 && a.series.every((s,i)=>{
      if (i%2) return true;
      const [issuer,method]=s.name.split(" · ");
      const other=method==="图谱与量价" ? "仅量价" : method==="仅收盘价" ? "收盘价＋图谱" : "";
      return other && s.name===issuer+" · "+method && a.series[i+1].name===issuer+" · "+other;
    });
    if (pairs) legend.classList.add("paired-legend");
    a.series.forEach((series,i)=>{
      const [issuer,method]=series.name.split(" · ");
      if (pairs && !(i%2)) legend.append(el("span","ink-issuer",issuer));
      const b=button("",pairs ? method : series.name,()=>{
        if (show.has(i) && show.size===1) return;
        if (show.has(i)) show.delete(i); else show.add(i);
        renderLabels(); draw();
      });
      if (workspace) {
        b.setAttribute("aria-label",series.name);
        const value=el("span","ink-value");
        // Reserve the series' longest reading to prevent the legend jumping
        // between rows as the pointer crosses zero on narrow screens.
        value.style.minInlineSize=Math.max(...series.values.map(v=>format(v).length))+"ch";
        readings.push(value); b.append(value);
      }
      const line=el("i");
      line.dataset.ink=String(i%6);
      line.style.borderTopColor=seriesColor(i);
      b.prepend(line); legend.append(b);
    });
    renderLabels();
    const details=el("details","chart-data");
    details.append(el("summary","","查看数据 · "+a.labels.length+" 行"),
      tabulate(["项目"+(unit?"（"+unit+"）":""),...a.series.map(s=>s.name)],
        a.labels.map((label,i)=>[label,...a.series.map(s=>s.values[i]==null?"—":String(s.values[i]))]),a.title));
    if (workspace) {
      const track=el("div","ink-readout");
      track.append(legend,cursor);
      box.append(track);
    } else box.append(legend);
    box.append(host,details);
    if ("ResizeObserver" in window) {
      const observer=new ResizeObserver(draw); observer.observe(host); observers.push(observer);
    }
    requestAnimationFrame(draw);
    return box;
  }
  const artifactLabels={line:"走势",bar:"对比",table:"数据",graph:"图谱"};
  const observers=[];
  const workspace=byId("workspace");
  const overlay=byId("folio-overlay");
  const compact=window.matchMedia("(max-width: 1050px)");
  let returnFocus;
  const background=[document.querySelector(".workspace-header"), document.querySelector(".notebook"), byId("conversation")];
  function arrangeFolio(visible) {
    if (!workspace) return;
    workspace.classList.toggle("has-folio",visible);
    overlay.hidden=!visible || !compact.matches;
    background.forEach(node=>node.inert=!overlay.hidden);
    const area=byId("tool-folio");
    if (!overlay.hidden) {
      area.setAttribute("role","dialog");
      area.setAttribute("aria-modal","true");
    } else {
      area.removeAttribute("role");
      area.removeAttribute("aria-modal");
    }
  }
  function dismiss() {
    const target=returnFocus?.isConnected && !returnFocus.disabled ? returnFocus : byId("chat-viewport");
    clear();
    target?.focus({preventScroll:true});
  }
  if (workspace) {
    overlay.addEventListener("click",dismiss);
    compact.addEventListener("change",()=>{
      const open=!byId("tool-folio").hidden;
      arrangeFolio(open);
      if (open && compact.matches) byId("tool-folio").querySelector(".back-to-case")?.focus();
    });
    document.addEventListener("keydown",event=>{
      if (overlay.hidden) return;
      if (event.key==="Escape") { event.preventDefault(); dismiss(); }
      if (event.key==="Tab") {
        const area=byId("tool-folio");
        const controls=[...area.querySelectorAll("button:not([disabled]), summary, a[href], [tabindex='0']")]
          .filter(node=>node.getClientRects().length);
        const first=controls[0], last=controls.at(-1);
        if (event.shiftKey && document.activeElement===first) { event.preventDefault(); last?.focus(); }
        if (!event.shiftKey && document.activeElement===last) { event.preventDefault(); first?.focus(); }
      }
    });
  }
  function clear() {
    observers.splice(0).forEach(o=>o.disconnect());
    const area=byId("tool-folio");
    area.replaceChildren(); area.hidden=true;
    if (workspace) { arrangeFolio(false); returnFocus=undefined; }
    else byId("dossier").hidden=false;
  }
  function snapshot(payload,day) {
    const items=list(payload.artifacts).slice(0,28);
    const artifacts=items.filter(x=>goodArtifact(x,day));
    const entries=sources(payload.evidence,day);
    const warnings=list(payload.warnings).slice(0,12).map(s=>string(s,650)).filter(Boolean);
    if (items.length!==artifacts.length) warnings.push("个别图表缺少有效记录或研究日不符，未展示。");
    return {artifacts,entries,warnings,day};
  }
  function figureFor(a,entries,focus,observers,day) {
      const figure=el("figure","artifact");
      const caption=el("figcaption");
      caption.append(el("span","",artifactLabels[a.type]),el("b","",a.title));
      const visual=a.type==="table" ? table(a,day) : a.type==="graph" ? graph(a,entries,focus) : chart(a,observers);
      figure.append(caption,visual);
      return figure;
  }
  function inlineAnswer(data,view,inlineCharts) {
    const blocks=data.answer_blocks;
    // Indices refer to the original tool payload, not the filtered list.
    // Never substitute another figure if a stale or malformed one was rejected.
    if (!Array.isArray(blocks) || !blocks.length || blocks.length>60 ||
        !blocks.some(b=>b?.type==="markdown" && typeof b.text==="string" && b.text.trim()) ||
        !blocks.every(b=>b?.type==="markdown" ? typeof b.text==="string" :
          b?.type==="source" ? Number.isInteger(b.evidence_index) && b.evidence_index>=0 && b.evidence_index<120 :
          b?.type==="artifact" && Number.isInteger(b.artifact_index) && b.artifact_index>=0 && b.artifact_index<28))
      return prose(data.answer);
    const answer=el("div","agent-answer");
    for (const block of blocks) {
      if (block.type==="markdown") {
        if (block.text.trim()) answer.append(prose(block.text));
        continue;
      }
      if (block.type==="source") {
        const [ref]=sources([data.evidence?.[block.evidence_index]],view.day);
        if (!ref) continue;
        const link=el("a","answer-source",ref.title+" · "+(ref.page ? "第 "+ref.page+" 页" : "原文")+" ↗");
        link.href=ref.url; link.target="_blank"; link.rel="noopener noreferrer";
        answer.append(link);
        continue;
      }
      const a=data.artifacts?.[block.artifact_index];
      if (!view.artifacts.includes(a)) continue;
      const figure=figureFor(a,[],{},inlineCharts,view.day);
      if (string(a.source)) figure.append(el("p","origin-note",string(a.source,500)));
      answer.append(figure);
    }
    return answer;
  }
  function open(view,request,partial=false,trigger,source) {
    clear();
    returnFocus=trigger;
    const area=byId("tool-folio");
    const {entries,artifacts,day}=view;
    const head=el("div","folio-bar");
    const back=button("back-to-case",workspace?"关闭 ×":"← 归档案例",()=>{
      if (workspace) dismiss();
      else { clear(); byId("folio-case").focus({preventScroll:true}); }
    });
    head.append(el("b","",(partial?"已查证部分":"研究底稿")+" · "+day),back);
    const content=el("div","folio-scroll");
    content.tabIndex=0;
    content.setAttribute("aria-label","本轮研究数据与来源");
    const requestTitle=el("p","folio-question", request.length>120?request.slice(0,120)+"…":request);
    content.append(requestTitle);
    const focus={};
    const references=sourceList(entries,focus);
    const shownNotes=new Set(), destinations=new Map();
    for (const a of artifacts) {
      const figure=figureFor(a,entries,focus,observers,day);
      if (string(a.source) && !(workspace && shownNotes.has(a.source))) {
        figure.append(el("p","origin-note",string(a.source,500)));
        shownNotes.add(a.source);
      }
      content.append(figure);
      const section=a.type==="table"?"数据表":"图表";
      if (!destinations.has(section)) destinations.set(section,figure.querySelector("figcaption"));
    }
    if (entries.length) {
      content.append(references);
      destinations.set("原文",references.querySelector("h4"));
    }
    if (workspace && destinations.size>1) {
      const nav=el("nav","folio-index");
      nav.setAttribute("aria-label","底稿分区");
      for (const [label,target] of destinations) {
        target.tabIndex=-1;
        nav.append(button("folio-jump","跳到"+label,()=>{
          target.focus({preventScroll:true});
          target.scrollIntoView({block:"start"});
        }));
      }
      requestTitle.after(nav);
    }
    if (!artifacts.length && !entries.length) content.append(el("p","origin-note","本轮没有可展示的图表或财报原文。"));
    area.append(head,content);
    if (!workspace) byId("dossier").hidden=true;
    area.hidden=false;
    arrangeFolio(true);
    if (source) focus.entry(entries.indexOf(source));
  }
  window.FinResults = Object.freeze({ prose, snapshot, open, clear, button, inlineAnswer });
})();
