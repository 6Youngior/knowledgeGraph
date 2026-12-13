/* Local DOM/SVG primitives shared by the dossier and tool results. No HTML sink. */
(() => {
  "use strict";
  const ns = "http://www.w3.org/2000/svg";
  const finite = Number.isFinite;
  // A paired comparison can contain six issuers, hence twelve curves.
  const inks = ["#98402a","#176654","#7c5d19","#4c5889","#793e77","#12647b",
                "#34442b","#94344e","#237f74","#6743a0","#b35d0e","#455d6f"];
  const seriesColor = i => inks[i%inks.length];
  function el(tag, name = "", text) {
    const element = document.createElement(tag);
    if (name) element.className = name;
    if (text != null) element.textContent = text;
    return element;
  }
  function svg(tag, attrs, label) {
    const node = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (label != null) node.textContent = label;
    return node;
  }
  function iso(s) {
    if (typeof s !== "string" || !/^\d{4}-\d\d-\d\d$/.test(s)) return false;
    const day = new Date(s);
    return finite(day.getTime()) && day.toISOString().slice(0, 10) === s;
  }
  function sourceURL(source, day) {
    if (!iso(day) || !iso(source?.available_at) || source.available_at > day ||
        !Number.isInteger(source.page) || source.page < 1 || typeof source.url !== "string") return "";
    let url;
    try { url = new URL(source.url); } catch { return ""; }
    if (url.protocol !== "https:" || url.host !== "static.cninfo.com.cn" || url.username || url.password ||
        !/\.pdf$/i.test(url.pathname)) return "";
    url.hash = "page=" + source.page;
    return url.href;
  }
  function pct(value) {
    return finite(value) ? (value > 0 ? "+" : value < 0 ? "−" : "") + Math.abs(value).toFixed(2) + "%" : "—";
  }
  // Fit a readable scale around the data; bar lengths and returns always reference zero.
  function ticks(values, count) {
    const lo = Math.min(0, ...values), hi = Math.max(0, ...values);
    const raw = (hi - lo || 1) / count;
    const p = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].find(n => n * p >= raw) * p;
    const min = Math.floor(lo / step), max = Math.ceil((hi || (lo ? 0 : 1)) / step);
    return Array.from({ length: max - min + 1 }, (_, i) => +(step * (min + i)).toPrecision(10));
  }
  function resetPlot(host) {
    for (const key of ["onpointermove","onpointerdown","onpointerleave","onblur","onfocus","onkeydown"]) host[key] = null;
    for (const attr of ["tabindex","role","aria-label","aria-valuemin","aria-valuemax","aria-valuenow","aria-valuetext"]) host.removeAttribute(attr);
  }
  // Measure with the actual axis font. Uniform steps alone are insufficient:
  // the first and last labels have different anchors near the plot edges.
  function labelWidths(root, texts) {
    const nodes = new Map([...new Set(texts)].map(text=>[text,svg("text",{},text)]));
    root.append(...nodes.values());
    const widths = new Map([...nodes].map(([text,node])=>[text,Math.ceil(node.getComputedTextLength())]));
    nodes.forEach(node=>node.remove());
    return widths;
  }
  function horizontalTicks(root, labels, x, w, h) {
    const n = labels.length;
    const sameYear = labels.every(t=>iso(t) && t.slice(0,4)===labels[0].slice(0,4));
    const text = labels.map(t=>sameYear ? t.slice(5) : t.length>10 ? t.slice(0,8)+"…" : t);
    const width = labelWidths(root,text);
    const gap = 14;
    // Space candidates by data index, retaining both ends when they fit.
    // Clamp text, not points. The readout and table retain every original label.
    for (let count=Math.min(n, Math.floor(w/32)); count>=1; count--) {
      const ticks=[];
      let end=-gap;
      for (let j=0; j<count; j++) {
        const i = count===1 ? n-1 : Math.round(j*(n-1)/(count-1));
        const half = width.get(text[i])/2;
        const center = Math.max(half+2,Math.min(w-2-half,x(i)));
        if (center-half < end+gap) break;
        ticks.push(svg("text",{class:"axis-label",x:center,y:h-6,"text-anchor":"middle"},text[i]));
        end=center+half;
      }
      if (ticks.length===count) { root.append(...ticks); return; }
    }
  }
  function plot(host, { labels, series, title, unit = "", type = "line", format, editorial = false, onInspect }) {
    resetPlot(host);
    const values = series.flatMap(s => s.values).filter(finite);
    if (!labels.length || !values.length) {
      host.textContent = "该时段没有数值记录。";
      return;
    }
    const n = labels.length, compact = host.clientWidth < 450;
    const w = Math.max(212, Math.round(host.clientWidth)), h = Math.max(150, Math.round(host.clientHeight));
    const scale = ticks(values, h > 260 ? 5 : 4);
    const root = svg("svg", { viewBox: "0 0 " + w + " " + h, "aria-hidden": "true" });
    host.replaceChildren(root);
    const axis = value => (Math.abs(value) >= 10000 || (value!==0 && Math.abs(value)<1e-5) ?
      Number(value.toPrecision(3)).toExponential(1) :
      value.toLocaleString("zh-CN", { maximumFractionDigits: 6 })) + unit;
    const widths = labelWidths(root,scale.map(axis));
    const left = Math.min(w / 3, Math.max(...widths.values()) + 13);
    const right = w - (editorial ? (compact ? 78 : 103) : compact ? 17 : 27), top = editorial ? 22 : 14, floor = h - 30;
    const x = i => type === "bar" ? left + (right - left) * (i + 0.5) / n :
      left + (right - left) * (n === 1 ? .5 : i / (n - 1));
    const y = value => floor - (floor - top) * (value - scale[0]) / (scale.at(-1) - scale[0]);
    const colors = editorial ? ["#9f3825","#252820"] : inks;
    for (const v of scale) {
      root.append(svg("path", { class: v === 0 ? "axis-zero" : "axis-grid", d: "M" + left + " " + y(v) + "H" + right }),
        svg("text", {x:left - 8, y:y(v) + 4, "text-anchor":"end",
          ...(widths.get(axis(v))>left-9 ? {textLength:left-9,lengthAdjust:"spacingAndGlyphs"} : {})}, axis(v)));
    }
    horizontalTicks(root,labels,x,w,h);
    series.forEach((s, k) => {
      const color = colors[(s.ink ?? k) % colors.length];
      let path = "", start = true;
      for (let i = 0; i < n; i++) {
        const a = s.values[i];
        if (!finite(a)) { start = true; continue; }
        if (type === "bar") {
          const stride = (right - left) / n * .75 / series.length;
          root.append(svg("rect", { x:x(i) + (k - series.length / 2) * stride,
            y:Math.min(y(0),y(a)), width:Math.max(.2,stride * .87), height:Math.abs(y(a)-y(0)), fill:color }));
        } else {
          path += (start ? "M" : "L") + x(i) + " " + y(a);
          if (i===n-1 || (!editorial && (n<=14 || (start && !finite(s.values[i + 1]))))) {
            root.append(svg("circle",{cx:x(i),cy:y(a),r:editorial ? 3.3 : i === n-1 ? 4.6 : 3.1,fill:color}));
          }
          start = false;
        }
      }
      if (path) root.append(svg("path",{d:path,fill:"none",stroke:color,"stroke-width":editorial ? 2.1 : 2.4,
        "stroke-linejoin":"round","stroke-dasharray":["none","7 4","2 3","10 3 2 3","none","3 4"][(s.ink ?? k)%6]}));
    });
    // Two type-set end labels replace a detached legend. Keep nearly tied returns legible.
    if (editorial) {
      const ends = series.map((s,k)=>({name:s.name, v:s.values.at(-1), color:colors[k]}))
        .filter(s=>finite(s.v)).sort((a,b)=>b.v-a.v);
      let previous = -50;
      for (const [i,end] of ends.entries()) {
        const ideal = y(end.v);
        const line = Math.max(previous+42,Math.min(ideal,floor-42*(ends.length-1-i)));
        previous = line;
        const x1 = right+(compact ? 12 : 22);
        root.append(svg("line",{x1:right+3,x2:x1-4,y1:ideal,y2:line,stroke:end.color,opacity:.5}),
          svg("text",{x:x1, y:line-3, class:"direct-name", color:end.color},end.name),
          svg("text",{x:x1, y:line+15, class:"direct-value", color:end.color},format(end.v)));
      }
    }
    const guide = svg("line",{y1:top,y2:floor,class:"axis-guide"});
    const tooltip = el("div","ink-tooltip");
    tooltip.setAttribute("aria-hidden","true");
    root.append(guide);
    if (!onInspect) host.append(tooltip);
    host.tabIndex = 0;
    host.setAttribute("role","slider");
    host.setAttribute("aria-label",title + "，按左右方向键查看明细");
    host.setAttribute("aria-valuemin","1");
    host.setAttribute("aria-valuemax",String(n));
    let index = n - 1;
    function show(i,visible=true) {
      index = Math.min(n-1,Math.max(0,i));
      if (onInspect) onInspect(index);
      guide.setAttribute("x1",x(index));
      guide.setAttribute("x2",x(index));
      guide.style.display = visible ? "" : "none";
      tooltip.hidden = !visible;
      const lines = [labels[index], ...series.map(s => s.name + "  " + (format ? format(s.values[index]) :
        finite(s.values[index]) ? String(s.values[index]) + unit : "—"))];
      tooltip.textContent = lines.join("\n");
      host.setAttribute("aria-valuenow",String(index+1));
      host.setAttribute("aria-valuetext",lines.join("，"));
      if (!onInspect) tooltip.style.left = Math.max(2,Math.min(w-tooltip.offsetWidth-2,x(index)+8))+"px";
    }
    show(index,false);
    host.onpointermove = host.onpointerdown = event => {
      const bounds=host.getBoundingClientRect();
      const ratio = ((event.clientX-bounds.left)*w/bounds.width-left)/(right-left);
      show(type === "bar" ? Math.floor(ratio*n) : Math.round(ratio*(n-1)));
    };
    host.onpointerleave = event => {
      if (event.pointerType!=="touch") show(onInspect ? n-1 : index,false);
    };
    host.onblur = () => show(onInspect ? n-1 : index,false);
    host.onfocus = () => show(index);
    host.onkeydown = event => {
      const key = event.key;
      if (key === "Escape") { show(onInspect ? n-1 : index,false); return; }
      if (!["ArrowRight","ArrowLeft","Home","End","ArrowDown","ArrowUp"].includes(key)) return;
      event.preventDefault();
      show(key === "Home" ? 0 : key === "End" ? n - 1 :
        index + (["ArrowRight","ArrowUp"].includes(key) ? 1 : -1));
    };
  }
  window.FinView = Object.freeze({el, iso, sourceURL, pct, plot, resetPlot, seriesColor});
})();
