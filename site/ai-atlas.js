/* Product and disclosure explorer. No price series, search provider, or model calls. */
(() => {
  "use strict";
  const {el,iso} = window.FinView;
  const byId = id => document.getElementById("atlas-" + id);
  const panel = document.getElementById("ai-atlas"), date = byId("date"), scope = byId("scope");
  const filter = byId("filter"), list = byId("company"), record = byId("record"), status = byId("status");
  const labels = {a_pool:"A 股研究池",a_reference:"其他 A 股",hk_reference:"港股参考",unmapped:"未映射证券"};
  const preferred = ["DeepSeek","百度集团","寒武纪","浪潮信息","中科曙光","阿里巴巴","腾讯控股","小米集团"];
  const sourceHosts = new Set(["static.cninfo.com.cn","www.hkexnews.hk","www1.hkexnews.hk","www.huaweicloud.com",
    "seed.bytedance.com","huggingface.co","www.alibabagroup.com","static.www.tencent.com","www.sse.com.cn",
    "www.minimax.cn","z.ai","www.mthreads.com","cloud.baidu.com","api-docs.deepseek.com"]);
  let data, request, maxDay, selection;
  const path = (company, edge) => company.name + " · " + edge.relation + " · " + edge.target;
  function source(raw, label) {
    let url;
    try { url = new URL(raw); } catch { return el("span","",label + "不可用"); }
    if (url.protocol !== "https:" || url.username || url.password || !sourceHosts.has(url.host))
      return el("span","",label + "不可用");
    const a = el("a","",label + " ↗");
    a.href = url.href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }
  function evidence(edge) {
    return iso(edge.available_at) && edge.available_at <= data.as_of && typeof edge.target === "string";
  }
  function render() {
    const row = data?.companies.find(c => c.name === list.value);
    record.replaceChildren();
    if (!row) return;
    selection = row.name;
    const heading = el("h4","",row.name);
    heading.append(el("small","",labels[row.scope] + (row.symbol ? " · " + row.symbol : "")));
    record.append(heading);
    for (const edge of row.edges.filter(evidence)) {
      const item = el("article");
      item.append(el("h5","",path(row,edge)), el("blockquote","",edge.quote));
      const proof = el("p","atlas-source",edge.available_at + " · ");
      proof.append(source(edge.url,"查看来源"));
      item.append(proof);
      const related = data.companies.flatMap(c => c === row ? [] :
        c.edges.filter(e => e.target === edge.target && evidence(e)).map(e => [c,e])).slice(0,4);
      if (related.length) {
        const same = el("details");
        same.append(el("summary","","同一业务或产品的其他记录"));
        for (const [company,other] of related) {
          const more = el("p","atlas-source",path(company,other) + " · " + other.available_at + " · ");
          more.append(source(other.url,"查看来源"));
          same.append(more);
        }
        item.append(same);
      }
      record.append(item);
    }
  }
  function options() {
    if (!data) return;
    const q = filter.value.trim().toLocaleLowerCase();
    const rank = n => preferred.includes(n) ? preferred.indexOf(n) : preferred.length;
    const rows = data.companies.filter(c => (!scope.value || c.scope === scope.value) &&
      [c.name,c.symbol,...c.edges.filter(evidence).map(e=>e.target)].some(s=>s?.toLocaleLowerCase().includes(q)));
    rows.sort((a,b) => rank(a.name)-rank(b.name) || a.name.localeCompare(b.name,"zh-CN"));
    list.replaceChildren(...rows.map(c => new Option(c.name + (c.symbol ? " · " + c.symbol : ""),c.name)));
    list.disabled = !rows.length;
    if (rows.some(c=>c.name===selection)) list.value = selection;
    status.textContent = data.as_of + " · 可查 " + data.companies.length + " 家" +
      (rows.length === data.companies.length ? "" : "，筛出 " + rows.length + " 家");
    render();
  }
  async function load(day) {
    request?.abort();
    const ctl = request = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 10000);
    data = null;
    record.replaceChildren();
    list.replaceChildren();
    list.disabled = true;
    status.textContent = "读取本地证据…";
    try {
      const res = await fetch("/api/ai-atlas" + (day ? "?as_of=" + encodeURIComponent(day) : ""),
                              {signal:ctl.signal,cache:"no-store"});
      if (!res.ok) throw Error();
      const p = await res.json();
      if (ctl !== request) return;
      if (!iso(p.as_of) || (day && p.as_of !== day) || !Array.isArray(p.companies)) throw Error();
      if (!maxDay) date.max = maxDay = p.as_of;
      date.value = p.as_of;
      data = p;
      options();
    } catch {
      if (ctl === request) status.textContent = "暂无这个日期的可核验资料，请检查日期或重开面板。";
    } finally {
      clearTimeout(timer);
    }
  }
  panel.addEventListener("toggle",()=>{if (panel.open && !data) load(date.value);});
  date.addEventListener("change",()=>{
    if (date.validity.valid && iso(date.value)) load(date.value);
    else status.textContent = "请选择不晚于当前研究时点的日期。";
  });
  scope.addEventListener("change",options);
  filter.addEventListener("input",options);
  list.addEventListener("change",render);
})();
