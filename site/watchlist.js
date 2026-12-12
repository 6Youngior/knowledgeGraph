'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const key = 'fingragh.watchlist.v1';
  const stocks = new Map(), groups = new Map(), filings = new Map(), history = new Map();
  let saved = new Set(), onlySaved = false, filter = '业务', category = 'biz:ups', selected = '002335.SZ';
  let page = 0, side = 0, search = '', results = [];
  const normalize = s => s.normalize('NFKC').toUpperCase().replace(/\s/g,'');
  const pct = x => x == null ? '—' : (x > 0 ? '+' : '') + x.toFixed(2) + '%';
  const cls = x => x > 0 ? 'up' : x < 0 ? 'down' : '';
  function el(tag, text, className) {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (className) n.className = className;
    return n;
  }
  function btn(text, fn, c) {
    const b = el('button', text, c);
    b.onclick = fn;
    return b;
  }
  function register(id, name, type, symbol) {
    if (!groups.has(id)) groups.set(id,{id,name,type,members:[]});
    const g = groups.get(id);
    g.members.push(symbol);
    stocks.get(symbol).groups.push(id);
  }
  function prepare(data) {
    const graph = data.graph, nodes = new Map(graph.nodes.map(n=>[n.id,n]));
    const sources = new Map(graph.sources.map(s=>[s.id,s]));
    for (const s of data.stocks) {
      const hk = s.symbol.endsWith('.HK');
      stocks.set(s.symbol,{...s,id:s.symbol,type:'股票',groups:[]});
      register('board:'+s.board,s.board,'市场',s.symbol);
      if (s.industry !== '未分类') register((hk?'HK:':'A:')+s.industry,s.industry,hk?'港股行业':'A股行业',s.symbol);
    }
    for (const edge of graph.edges) {
      if (edge.type==='DISCLOSES_BUSINESS') {
        const symbol=nodes.get(edge.source).properties.symbol, product=nodes.get(edge.target);
        if (!stocks.has(symbol)) continue;
        const id='biz:'+product.id;
        register(id,product.label,'业务',symbol);
        filings.set(symbol+'/'+id,{...sources.get(edge.source_ids[0]),quote:edge.evidence});
      } else if (['HAS_FLOW','HAS_RETURN'].includes(edge.type)) {
        const symbol=nodes.get(edge.source).label;
        history.set(symbol,{...history.get(symbol),...nodes.get(edge.target).properties});
      } else if (edge.type==='LISTED_AS' && edge.target.endsWith('.HK')) {
        const a=nodes.get(edge.source).properties.symbol,h=nodes.get(edge.target).label;
        if (stocks.has(a) && stocks.has(h)) { stocks.get(a).other=h; stocks.get(h).other=a; }
      }
    }
    for (const g of groups.values()) {
      g.members.sort((a,b)=>(stocks.get(b).day_pct??-Infinity)-(stocks.get(a).day_pct??-Infinity)||a.localeCompare(b));
    }
    $('date').textContent=data.as_of+' · 收盘快照';
    $('coverage').textContent=stocks.size.toLocaleString('en-US')+' 个证券代码　/　'+[...groups.values()].filter(g=>g.type.endsWith('行业')).length+' 个行业分组　/　'+filings.size+' 条财报业务关系';
    results=[...groups.values()].sort((a,b)=>b.members.length-a.members.length||a.name.localeCompare(b.name,'zh')).concat([...stocks.values()]);
    for(const r of results) r.lookup=normalize(r.name+' '+r.id+' '+(r.type==='股票'?r.symbol.split('.')[1]+r.symbol.split('.')[0]:''));
  }
  function valid(id){return stocks.has(id)||groups.has(id)}
  function read(text) {
    const list=JSON.parse(text);
    if (!Array.isArray(list)||!list.every(s=>typeof s==='string')) throw Error('自选格式无效');
    return list.filter(valid);
  }
  function store(){
    try { localStorage.setItem(key,JSON.stringify([...saved])); $('notice').textContent=''; }
    catch { $('notice').textContent='浏览器不允许保存，请导出自选备份。'; }
    render();
  }
  function star(id, full=false) {
    const hit=saved.has(id), item=groups.get(id)||stocks.get(id);
    const action=hit?'移出自选':'加入自选';
    const b=btn((hit?'★':'☆')+(full?' '+(hit?'已自选':item.type==='股票'?'自选股票':'自选板块'):''),()=>{
      if (hit) saved.delete(id); else saved.add(id);
      store();
    },'star');
    b.setAttribute('aria-pressed',String(hit));
    b.title=action+' · '+item.name;
    b.setAttribute('aria-label',b.title);
    return b;
  }
  function pager(id,total,size,index,move) {
    const p=$(id),count=Math.ceil(total/size);
    p.replaceChildren();
    p.hidden=count<=1;
    if(p.hidden)return;
    const prev=btn('上一页',()=>move(index-1)),next=btn('下一页',()=>move(index+1));
    prev.disabled=index<=0; next.disabled=index+1>=count;
    p.append(prev,el('span',(index+1)+' / '+count+' · '+total+' 项'),next);
  }
  function choose(id,interactive=true) {
    if (stocks.has(id)) {
      selected=id;
      const ids=stocks.get(id).groups;
      if(!ids.includes(category)) category=ids.find(g=>g.startsWith('biz:'))||ids.at(-1);
    } else {
      category=id;
      if(!groups.get(id).members.includes(selected)) selected=groups.get(id).members[0];
    }
    page=Math.floor(groups.get(category).members.indexOf(selected)/8);
    render();
    if (interactive && matchMedia('(max-width:810px)').matches) $('map').scrollIntoView({block:'start'});
  }
  function catalog(){
    $('mine').textContent='我的自选 '+saved.size;
    $('mine').classList.toggle('active',onlySaved);
    $('browse').classList.toggle('active',!onlySaved);
    $('search').placeholder=onlySaved?'搜索自选股票与板块':'搜名称、代码、行业或业务';
    $('filters').replaceChildren();
    const types=['全部','业务','A股行业','港股行业','市场','股票'];
    for (const t of types) $('filters').append(btn(t,()=>{filter=t;side=0;catalog()},filter===t?'active':''));
    const code=/^\d{5,6}$/.test(search);
    const items=results.filter(r=>(!onlySaved||saved.has(r.id))&&(filter==='全部'||r.type===filter)&&
      (code?r.id.split('.')[0]===search:r.lookup.includes(search)));
    const size=9;
    side=Math.max(0,Math.min(side,Math.ceil(items.length/size)-1));
    const box=$('catalog');
    box.replaceChildren();
    if(!items.length){
      box.append(el('div',onlySaved&&!saved.size?'还没有自选。去全部市场，点 ☆ 收藏股票或板块。':'没有匹配结果。试试完整代码或简称。','empty'));
      if(onlySaved)box.append(btn('去全部市场',()=>switchMode(false)));
    }
    for(const r of items.slice(side*size,(side+1)*size)){
      const row=el('div',null,'row'+([selected,category].includes(r.id)?' selected':''));
      const pick=btn(r.name,()=>choose(r.id));
      pick.append(el('small',r.type==='股票'?r.id+' · '+r.industry:r.type+' · '+r.members.length+' 只'));
      row.append(pick);
      if (onlySaved) {
        const values=r.members?r.members.map(id=>stocks.get(id).day_pct).filter(v=>v!=null):[];
        const change=r.members?(values.length?values.reduce((a,b)=>a+b,0)/values.length:null):r.day_pct;
        const value=el('span',r.suspended?'停牌':pct(change),'daily '+cls(change));
        value.title=r.members?'当日等权涨跌，剔除停牌':'当日涨跌';
        row.append(value);
      }
      row.append(star(r.id));box.append(row);
    }
    pager('catalogPager',items.length,size,side,n=>{side=n;catalog();box.scrollTop=0});
  }
  function connectors(){
    const svg=$('chart').querySelector('svg'),branch=$('chart').querySelector('.branch');
    svg.replaceChildren();
    if(!svg.clientWidth)return;
    const bounds=svg.getBoundingClientRect(),r=branch.getBoundingClientRect();
    const x=r.right-bounds.left,y=r.top+r.height/2-bounds.top;
    for(const leaf of $('chart').querySelectorAll('.leaf')){
      const b=leaf.getBoundingClientRect(),u=b.left-bounds.left,v=b.top+b.height/2-bounds.top;
      const p=document.createElementNS('http://www.w3.org/2000/svg','path');
      p.setAttribute('d','M'+x+' '+y+' C'+(x+u)/2+' '+y+' '+(x+u)/2+' '+v+' '+u+' '+v);
      p.setAttribute('stroke',leaf.classList.contains('chosen')?'#126b5e':'#b1bcb5');
      p.setAttribute('stroke-width',leaf.classList.contains('chosen')?'2':'1');
      p.setAttribute('fill','none');svg.append(p);
    }
  }
  function chart(){
    const g=groups.get(category),n=g.members.length;
    const cap=el('div',null,'cap'),heading=el('div',null,'heading');
    cap.append(el('strong',g.type==='业务'?'财报核验 · 细分业务':g.type==='市场'?'上市市场':'东方财富 · '+g.type),el('span','收盘价　 /　 当日涨跌'));
    heading.append(el('h2',g.name),el('small',n+' 只'),star(category,true));
    const changes=g.members.map(s=>stocks.get(s).day_pct).filter(v=>v!=null);
    const avg=changes.length?pct(changes.reduce((a,b)=>a+b,0)/changes.length):'—';
    $('group').replaceChildren(cap,heading,el('p','等权涨跌 '+avg+'　·　上涨 '+changes.filter(x=>x>0).length+'　下跌 '+changes.filter(x=>x<0).length+'　持平 '+changes.filter(x=>x===0).length+'　停牌 '+(n-changes.length)));
    const branch=el('div',g.name,'branch'),twigs=el('div',null,'twigs');
    branch.append(el('small',g.type==='业务'?'披露此业务':g.type==='市场'?'上市于此':'归属该行业'));
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('aria-hidden','true');
    for (const id of g.members.slice(page*8,page*8+8)){
      const s=stocks.get(id),row=el('div',null,'leaf'+(id===selected?' chosen':''));
      const b=btn(null,()=>{selected=id;render()});
      const name=el('b',s.name);name.append(el('small',id));
      b.append(name,el('span',s.close.toFixed(id.endsWith('.HK')?3:2)),el('span',s.suspended?'停牌':pct(s.day_pct),cls(s.day_pct)));
      row.append(b,star(id));twigs.append(row);
    }
    $('chart').replaceChildren(svg,branch,twigs);
    pager('pager',n,8,page,p=>{page=p;selected=g.members[p*8];render()});
    connectors();
  }
  function detail(){
    const s=stocks.get(selected),h=history.get(selected)||{},d=$('detail');
    const heading=el('div',null,'heading');
    heading.append(el('h3',s.name),el('small',s.symbol+' · '+s.currency),star(selected,true));
    const metrics=el('div',null,'metrics');
    for(const [key,val,x] of [['收盘价',s.close.toFixed(selected.endsWith('.HK')?3:2)],['当日涨跌',s.suspended?'停牌':pct(s.day_pct),s.day_pct],['20 日涨跌',h.pct==null?'未覆盖':pct(h.pct),h.pct],['5 日主力净额',h.cny==null?'未覆盖':(h.cny/1e8).toFixed(2)+' 亿',h.cny]]){
      const m=el('div');m.append(el('small',key),el('b',val,cls(x)));metrics.append(m);
    }
    const tags=el('div',null,'tags');
    for(const id of s.groups)tags.append(btn(groups.get(id).name,()=>choose(id)));
    if (s.other)tags.append(btn('同发行人 · '+s.other,()=>choose(s.other)));
    const links=el('div',null,'tags links');
    links.append(el('small','同花顺'));
    for(const [name,url] of Object.entries(s.links)){
      const a=el('a',name+' ↗');
      a.href=url;a.target='_blank';a.rel='noopener noreferrer';links.append(a);
    }
    d.replaceChildren(heading,links,metrics,tags);
    if(quoteSymbol!==selected)resetQuote();
    if(s.check){
      const ok=s.close===s.check.close&&s.day_pct===s.check.day_pct;
      const note=el('div',null,'meta');
      note.append(el('span','同花顺日线交叉核对 · 收盘 '+s.check.close.toFixed(2)+' / 涨跌 '+pct(s.check.day_pct)+(ok?'　✓ 一致':'　存在差异')));
      if(h.provider)note.append(el('span','　·　20 日涨跌用'+h.provider));
      d.append(note);
    }
    const evidence=filings.get(selected+'/'+category)||filings.get(selected+'/'+s.groups.find(id=>id.startsWith('biz:')));
    if (evidence){
      const quote=el('blockquote'),link=el('a',evidence.title+' · 第 '+evidence.page+' 页 ↗');
      link.href=evidence.url;link.target='_blank';link.rel='noopener noreferrer';
      quote.append(link,el('p',evidence.quote));d.append(quote);
    } else d.append(el('small','该证券仅有名录与行业分类，尚未收录对应的财报业务证据。'));
  }
  function render(){catalog();chart();detail()}
  function switchMode(mine){
    onlySaved=mine;side=0;filter='全部';search='';$('search').value='';
    if(mine&&saved.size){
      const first=[...saved][0];
      if(groups.has(first)){category=first;selected=groups.get(first).members[0];}
      else{
        selected=first;
        const ids=stocks.get(first).groups;
        category=ids.find(g=>g.startsWith('biz:'))||ids.at(-1);
      }
      page=Math.floor(groups.get(category).members.indexOf(selected)/8);
      render();
    } else catalog();
  }
  let quoteSymbol='',timer,request;
  function resetQuote(){
    clearInterval(timer);
    $('auto').checked=false;
    request?.abort();request=null;
    quoteSymbol=selected;
    $('live').textContent='';
    $('refresh').disabled=false;
  }
  async function refresh(){
    if(request || document.hidden)return;
    const active=new AbortController(), symbol=selected;
    request=active;
    $('refresh').disabled=true;
    $('live').textContent='正在查询 '+symbol+' …';
    try{
      const params=new URLSearchParams({symbol,provider:$('provider').value});
      const response=await fetch('/api/market-quote?'+params,{method:'POST',signal:active.signal});
      const value=await response.json();
      if(active!==request)return;
      if(!response.ok||value.symbol!==symbol)throw Error(value.detail||'行情不可用');
      const time=value.quote_time?value.quote_time.replace('T',' ').replace('+08:00',''):'行情源未提供报价时间';
      $('live').textContent=[symbol,value.provider,value.price+' '+value.currency,
        value.day_pct==null?'':pct(value.day_pct),time,value.note].filter(Boolean).join(' · ');
    }catch(e){
      if(active!==request)return;
      resetQuote();$('live').textContent='未更新 · '+e.message;
    }finally{
      if(active===request){request=null;$('refresh').disabled=false}
    }
  }
  async function start(){
    const offline=$('embedded');
    const data=offline?JSON.parse(offline.textContent):await fetch('/api/market-explorer').then(r=>{if(!r.ok)throw Error('快照不可用，请核对研究日期和数据目录');return r.json()});
    if(offline)$('home').href='#';
    else {
      $('quotes').hidden=false;
      $('refresh').onclick=refresh;
      $('provider').onchange=resetQuote;
      $('auto').onchange=()=>{
        clearInterval(timer);
        if($('auto').checked){refresh();timer=setInterval(refresh,60000)}
      };
    }
    prepare(data);
    try{saved=new Set(read(localStorage.getItem(key)||'[]'))}
    catch{$('notice').textContent='暂时无法读取浏览器自选，可从备份导入。'}
    $('mine').onclick=()=>switchMode(true);
    $('browse').onclick=()=>switchMode(false);
    $('search').oninput=e=>{search=normalize(e.target.value);filter='全部';side=0;catalog();$('catalog').scrollTop=0};
    $('export').onclick=()=>{
      const a=el('a');a.href=URL.createObjectURL(new Blob([JSON.stringify([...saved])],{type:'application/json'}));
      a.download='FinGragh-watchlist.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
    };
    $('import').onclick=()=>$('file').click();
    $('file').onchange=async e=>{
      const file=e.target.files[0];if(!file)return;
      try{
        if(file.size>1000000) throw Error();
        const ids=read(await file.text());
        if(!ids.length) throw Error();
        const count=saved.size;
        for (const id of ids)saved.add(id);
        store();switchMode(true);
        $('notice').textContent+=' 已合并 '+(saved.size-count)+' 项新自选。';
      } catch {$('notice').textContent='未找到有效自选，请使用本页导出的 JSON 文件。'}
      e.target.value='';
    };
    $('workspace').hidden=false;choose(selected,false);
    new ResizeObserver(connectors).observe($('chart'));
  }
  start().catch(e=>{$('notice').textContent='读取失败 · '+e.message});
})();
