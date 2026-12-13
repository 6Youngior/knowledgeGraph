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
    capital=data.capital;
    const graph = data.graph, nodes = new Map(graph.nodes.map(n=>[n.id,n]));
    const sources = new Map(graph.sources.map(s=>[s.id,s]));
    prepareStudy(data);
    layers(graph,nodes);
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
        if(edge.type==='HAS_FLOW'&&nodes.get(edge.target).properties.window!==5)continue;
        history.set(symbol,{...history.get(symbol),...nodes.get(edge.target).properties});
      } else if (edge.type==='LISTED_AS' && edge.target.endsWith('.HK')) {
        const a=nodes.get(edge.source).properties.symbol,h=nodes.get(edge.target).label;
        if (stocks.has(a) && stocks.has(h)) { stocks.get(a).other=h; stocks.get(h).other=a; }
      }
    }
    for (const g of groups.values()) {
      g.members.sort((a,b)=>(stocks.get(b).day_pct??-Infinity)-(stocks.get(a).day_pct??-Infinity)||a.localeCompare(b));
    }
    const dates=capital.main.dates;
    $('date').textContent=dates&&dates.A!==dates.HK?'A '+dates.A+' / 港 '+dates.HK:capital.main.price_day+' · 收盘快照';
    $('coverage').textContent=stocks.size.toLocaleString('en-US')+' 个证券代码　/　'+[...groups.values()].filter(g=>g.type.endsWith('行业')).length+' 个行业分组　/　'+filings.size+' 条财报业务关系';
    const info=el('details',null,'coverageInfo');
    info.append(el('summary','资金数据覆盖与更新时间'));
    for(const [k,label] of Object.entries(metricsBySource)){
      const block=capital[k], day=k==='main'?block.day:block.days.at(-1);
      const count=k==='main'?Object.keys(block.main).length:(block.covered ?? Object.values(block.series).filter(v=>v.at(-1)).length);
      info.append(el('p',label+'　'+day+' · '+count+' 只　'+capital.notes[k]));
    }
    const archive=graph.nodes.filter(n=>n.type==='SectorFlow'&&n.properties.window===20);
    const complete=archive.filter(n=>n.properties.members===n.properties.covered).length;
    info.append(el('p','20 日主力归档　'+data.as_of+' · '+complete+' / '+archive.length+' 个业务成分齐全。可做主力时序比较的业务 '+expandedStudy.sectors.length+' 个，每组至少 3 只。'));
    info.append(el('small','行情名录与财报图谱按原快照展示。资金数据独立更新，各项按自己的截止日计算。'));
    info.append(el('p','固定财报图谱与主力相关性研究截至 '+data.as_of+'，资金和行情面板单独更新。'));
    if(data.updater==='1')info.append(el('p','本机日更 · 北京时间 08:45、18:30 检查。'));
    if(data.updater==='cloud'||capital.cloud){
      info.append(el('p',capital.cloud?'GitHub Actions · 计划每天北京时间 08:45、18:30 更新。':'正在等待 GitHub 快照，当前展示本机数据。'));
      if(data.updater==='cloud')info.append(el('small','服务每 30 分钟同步一次，刷新页面加载最新快照。'));
    }
    if(capital.last){
      const names={...metricsBySource,prices:'行情',active:'港股通活跃榜'};
      info.append(el('p','上次检查 '+capital.last.checked.slice(0,16).replace('T',' ')+' · 北京时间'));
      for(const [k,result] of Object.entries(capital.last.sources))info.append(el('small',names[k]+' '+result+'　'));
    }
    $('coverage').after(info);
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
    flowOrder=false;
    if (stocks.has(id)) {
      if (mode==='events' && mineOnly && id!==selected) {kind='全部';pickedEvent=''}
      if(mode==='relations')mode='members';
      if((mode==='flows'||mode==='timing')&&!(interactive===false&&metric)){
        if(id.endsWith('.HK'))metric='south';
        else if(metric==='south'||!capital.main.main[id])metric='margin';
      }
      selected=id;
      const ids=stocks.get(id).groups;
      if(!ids.includes(category)) category=ids.find(g=>g.startsWith('biz:'))||ids.at(-1);
    } else {
      category=id;
      if((mode==='flows'||mode==='timing')&&groups.get(id).type==='A股行业')metric='margin';
      if(!groups.get(id).members.includes(selected)){
        const members=groups.get(id).members;
        selected=mode==='chain'?members.find(s=>linksData.some(l=>l.from===s||l.to===s))||members[0]:members[0];
      }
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
    $('group').replaceChildren(cap,heading,el('p','等权涨跌 '+avg+'　·　上涨 '+changes.filter(x=>x>0).length+'　下跌 '+changes.filter(x=>x<0).length+'　持平 '+changes.filter(x=>x===0).length+'　停牌或缺价 '+(n-changes.length)));
    const branch=el('div',g.name,'branch'),twigs=el('div',null,'twigs');
    branch.append(el('small',g.type==='业务'?'披露此业务':g.type==='市场'?'上市于此':'归属该行业'));
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('aria-hidden','true');
    for (const id of g.members.slice(page*8,page*8+8)){
      const s=stocks.get(id),row=el('div',null,'leaf'+(id===selected?' chosen':''));
      const b=btn(null,()=>{selected=id;render()});
      const name=el('b',s.name);name.append(el('small',id));
      b.append(name,el('span',s.close.toFixed(id.endsWith('.HK')?3:2)),el('span',s.stale?'未更新':s.suspended?'停牌':pct(s.day_pct),cls(s.day_pct)));
      row.append(b,star(id));twigs.append(row);
    }
    $('chart').replaceChildren(svg,branch,twigs);
    pager('pager',n,8,page,p=>{page=p;selected=g.members[p*8];render()});
    connectors();
  }
  // These edges describe overlap, never an inferred transfer of capital.
  const overlaps=new Map(), totals=new Map(), individual=new Map();
  const params=new URLSearchParams(location.search);
  let mode=['relations','flows','chain','timing','events'].includes(params.get('tab'))?params.get('tab'):'members';
  let windowSize=5, peer='', flowOrder=false;
  const money=v=>v==null?'未覆盖':(v>0?'+':'')+(Math.abs(v)<1e7?(v/1e4).toFixed(2)+' 万':(v/1e8).toFixed(2)+' 亿');
  function layers(graph,nodes){
    for(const e of graph.edges){
      if(e.type==='SHARES_ISSUERS'){
        for(const [a,b] of [[e.source,e.target],[e.target,e.source]]){
          const key='biz:'+a;
          if(!overlaps.has(key)) overlaps.set(key,[]);
          overlaps.get(key).push({id:'biz:'+b,shared:e.symbols});
        }
      }
      if(e.type==='HAS_SECTOR_FLOW'||e.type==='HAS_FLOW'){
        const props=nodes.get(e.target).properties;
        if(e.type==='HAS_SECTOR_FLOW')totals.set('biz:'+e.source+'/'+props.window,props);
        else individual.set(nodes.get(e.source).label+'/'+props.window,props);
      }
    }
  }
  function tabChange(next){
    mode=next;flowOrder=false;render();
  }
  function explain(skip){
    const line=el('div',null,'tags');
    for(const id of ['biz:server','biz:ai-server','biz:transceiver','biz:ups']){
      if(id!==skip)line.append(btn(groups.get(id).name,()=>choose(id)));
    }
    return line;
  }
  function relationView(panel){
    const focus=groups.get(category);
    let peers=overlaps.get(category)||[];
    if(focus.type!=='业务'){
      const bag=new Set(focus.members);
      peers=[...groups.values()].filter(g=>g.type==='业务').map(g=>({id:g.id,shared:g.members.filter(s=>bag.has(s))})).filter(p=>p.shared.length);
    }
    peers=peers.slice().sort((a,b)=>b.shared.length-a.shared.length||a.id.localeCompare(b.id));
    if(!peers.length){
      panel.append(el('p',focus.type==='业务'?'暂未发现同时披露其他业务的公司。':'当前分组未匹配到财报业务。可查看以下示例。','empty'),explain(category));
      return;
    }
    let current=peers.find(p=>p.id===peer)||peers.find(p=>p.shared.includes(selected))||peers[0];
    peer=current.id;
    if(!current.shared.includes(selected))selected=current.shared[0];
    const other=groups.get(peer);
    const head=el('div',null,'relationHead');
    head.append(el('strong',focus.name+' × '+other.name),el('span','共同 '+current.shared.length+' 家 · 合并去重 '+new Set([...focus.members,...other.members]).size+' 家'));
    const diagram=el('div',null,'web'),left=el('div',null,'rootBox'),mid=el('div',null,'firms'),right=el('div',null,'peers');
    left.append(el('b',focus.name),el('small',focus.members.length+' 只成分股'));
    const visible=peers.slice(0,8);
    if(!visible.includes(current))visible[visible.length-1]=current;
    const all=[...new Set(visible.flatMap(p=>p.shared))];
    // For large industries, display the selected peer and its issuer paths.
    const ids=all.length>10?current.shared:all;
    for(const id of ids){
      const s=stocks.get(id);
      const b=btn(s.name,()=>{
        selected=id;
        if(!current.shared.includes(id))peer=visible.find(p=>p.shared.includes(id)).id;
        render();
      },id===selected?'picked':current.shared.includes(id)?'connected':'');
      b.dataset.id=id;b.append(el('small',id));
      mid.append(b);
    }
    for(const p of visible){
      const b=btn(groups.get(p.id).name,()=>{peer=p.id;selected=p.shared.includes(selected)?selected:p.shared[0];render()},p===current?'picked':'');
      b.dataset.id=p.id;b.append(el('small','共同 '+p.shared.length+' 家'));right.append(b);
    }
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('aria-hidden','true');
    diagram.append(svg,left,mid,right);
    panel.append(head,diagram);
    if(peers.length>8){
      const menu=el('select');
      menu.setAttribute('aria-label','全部关联业务');
      for(const p of peers)menu.add(new Option(groups.get(p.id).name+' · '+p.shared.length+' 家',p.id,false,p.id===peer));
      menu.onchange=()=>{peer=menu.value;render()};
      panel.append(menu);
    }
    const jump=el('div',null,'tags');
    jump.append(btn('转到'+other.name+' →',()=>{const old=category;peer=old;choose(other.id)}),
      btn('查看'+focus.name+'资金',()=>tabChange('flows')));
    panel.append(jump,el('small','连线表示同一公司属于两个分组，不代表供货、因果或资金转移。'));
    const proof=el('div',null,'evidence');
    proof.append(el('strong',stocks.get(selected).name+' · 关联依据'));
    for(const id of [category,peer]){
      const f=filings.get(selected+'/'+id);
      const item=el('div');
      item.append(el('b',groups.get(id).name));
      if(f){
        const a=el('a',f.title+' · 第 '+f.page+' 页 ↗');
        a.href=f.url;a.target='_blank';a.rel='noopener noreferrer';
        item.append(a,el('p',f.quote));
      } else item.append(el('small','来自证券名录的市场或行业分类'));
      proof.append(item);
    }
    panel.append(proof);
    const draw=()=>{
      if(!diagram.isConnected)return;
      const bounds=svg.getBoundingClientRect();
      svg.replaceChildren();
      function connect(a,b,highlight){
        const one=a.getBoundingClientRect(),two=b.getBoundingClientRect();
        const x=one.right-bounds.left,u=two.left-bounds.left,y=one.top+one.height/2-bounds.top,v=two.top+two.height/2-bounds.top;
        const path=document.createElementNS('http://www.w3.org/2000/svg','path');
        path.setAttribute('d','M'+x+' '+y+' C'+(x+u)/2+' '+y+' '+(x+u)/2+' '+v+' '+u+' '+v);
        path.setAttribute('stroke',highlight?'#147461':'#bdc9c3');
        path.setAttribute('stroke-width',highlight?2:1);
        path.setAttribute('fill','none');
        if(highlight)svg.append(path);else svg.prepend(path);
      }
      for(const firm of mid.children){
        const id=firm.dataset.id;
        if(left.getBoundingClientRect().right<firm.getBoundingClientRect().left)connect(left,firm,current.shared.includes(id));
        visible.forEach((p,i)=>{if(p.shared.includes(id))connect(firm,right.children[i],p===current)});
      }
    };
    draw();networkObserver=new ResizeObserver(draw);networkObserver.observe(diagram);
  }
  let networkObserver;
  const metricsBySource={main:'主力净额',margin:'融资净买入',south:'港股通持股变动估值'};
  let capital,metric=Object.hasOwn(metricsBySource,params.get('metric'))?params.get('metric'):'';
  function sourcePicker(panel,timing=false){
    const hk=selected.endsWith('.HK');
    if(hk)metric='south';
    else if(!metric||metric==='south')metric=(timing?study.sectors.some(s=>'biz:'+s.id===category):category.startsWith('biz:'))?'main':'margin';
    const bar=el('div',null,'tags sourceTabs');
    for(const k of (hk?['south']:['main','margin'])){
      const b=btn(metricsBySource[k],()=>{metric=k;windowSize=5;point=-1;flowOrder=false;render()},metric===k?'picked':'');
      b.setAttribute('aria-pressed',String(k===metric));bar.append(b);
    }
    const block=capital[metric];
    bar.append(external('来源 · '+(metric==='main'?(timing||windowSize===20?study.as_of:block.day):block.days.at(-1)),capital.links[metric]));
    panel.append(bar);
  }
  function aggregate(g,n,k){
    const block=capital[k], main=k==='main';
    if(main && n===20)return totals.get(g.id+'/20');
    const by={},dates=main?[]:block.days.slice(-n);
    const daily=dates.map(()=>0);
    for(const id of g.members){
      if(main){
        const v=block.main[id]?.[[1,5,10].indexOf(n)];
        if(v!=null)by[id]=v;
      }else{
        if(!block.series && n===5){
          const v=block.recent5?.[id];if(v!=null)by[id]=v;
          continue;
        }
        const path=block.series?.[id]?.slice(-n);
        if(!path||path.length!==n||!path.every(Boolean))continue;
        by[id]=path.reduce((a,x,i)=>{daily[i]+=x[0];return a+x[0]},0);
      }
    }
    const amounts=Object.values(by);
    if(!amounts.length)return;
    const historic=totals.get(g.id+'/'+n);
    if(main && historic?.end===block.day && historic.covered===amounts.length)return historic;
    return {by_symbol_cny:by,covered:amounts.length,members:g.members.length,net_cny:amounts.reduce((a,x)=>a+x,0),
      dates,start:dates[0],end:main?block.day:(block.recent_day||dates.at(-1)),daily_cny:main||!block.series?null:daily};
  }
  function pulse(panel,g){
    if(metric==='main')return;
    const series=capital[metric].series;
    const rank=[];
    for(const group of groups.values()){
      if(group.type!==g.type)continue;
      const paths=group.members.map(id=>series[id]?.slice(-10)).filter(r=>r?.length===10&&r.every(Boolean));
      if(paths.length<3)continue;
      const sum=i=>paths.reduce((n,r)=>n+r.slice(i,i+5).reduce((v,x)=>v+x[0],0),0);
      rank.push({group,prev:sum(0),last:sum(5),n:paths.length});
    }
    if(!rank.length)return;
    rank.sort((a,b)=>b.prev-a.prev);
    rank.forEach((r,i)=>r.prior=i+1);
    rank.sort((a,b)=>b.last-a.last);
    rank.forEach((r,i)=>r.delta=r.prior-i-1);
    const top=rank.find(r=>r.group===g);
    const card=el('details',null,'rotTable');
    const summary=top?'本板块第 '+(rank.indexOf(top)+1)+' / '+rank.length+' · '+(top.delta===0?'持平':(top.delta>0?'上升 ':'下降 ')+Math.abs(top.delta)+' 位'):'可比板块 '+rank.length+' 个';
    card.append(el('summary','近 5 期资金排名变化 · '+summary));
    const ds=capital[metric].days;
    card.append(el('small','前期 '+ds.at(-10)+' 至 '+ds.at(-6)+'　近期 '+ds.at(-5)+' 至 '+ds.at(-1)+'。按净额从高到低，限两个窗口都有数据的相同成分，至少 3 只。'));
    const list=el('div',null,'shiftList');
    rank.forEach((r,i)=>{
      const b=btn(null,()=>choose(r.group.id),r===top?'picked':'');
      b.append(el('span',(i+1)+' '+r.group.name+' · '+r.n+' 只'),el('span',money(r.prev)+' → '+money(r.last)),el('b',r.delta===0?'—':(r.delta>0?'↑ ':'↓ ')+Math.abs(r.delta),cls(r.delta)));
      list.append(b);
    });
    card.append(list);panel.append(card);
  }
  function priceTable(panel,g){
    pulse(panel,g);
    const menu=el('details',null,'rotTable');
    menu.append(el('summary','多周期强弱排名 · '+(capital.main.dates?.[selected.endsWith('.HK')?'HK':'A']||capital.main.price_day)+' · '+g.type));
    const table=el('div',null,'rankGrid');
    const periods=['当日','5 日','10 日','20 日','60 日'];
    const rows=[...groups.values()].filter(x=>x.type===g.type&&(x.type!=='市场'||x.members[0].endsWith('.HK')===selected.endsWith('.HK'))).map(x=>{
      const vals=x.members.map(id=>capital.main.momentum[id]).filter(Boolean);
      return {x,count:vals.length,v:periods.map((_,i)=>vals.length?vals.reduce((v,row)=>v+row[i],0)/vals.length:null)};
    }).filter(r=>r.count>0);
    let col=1;
    function sort(){
      table.replaceChildren(el('small','板块 / 样本'));
      periods.forEach((label,i)=>table.append(btn(label+(col===i?' ↓':''),()=>{col=i;sort()})));
      rows.sort((a,b)=>b.v[col]-a.v[col]);
      rows.forEach(({x,v,count},idx)=>{
        const b=btn((idx+1)+' '+x.name+' · '+count,()=>choose(x.id),x===g?'picked':'');
        table.append(b);
        v.forEach(y=>table.append(el('span',pct(y),cls(y))));
      });
    }
    sort();
    menu.append(el('small','点表头按涨跌幅降序排列。腾讯行情区间涨跌等权平均，剔除停牌及字段缺失。新股可能仅含上市后区间。'),table);
    panel.append(menu);
  }
  function flowView(panel){
    sourcePicker(panel);
    if(windowSize===20&&metric==='main'&&!category.startsWith('biz:'))windowSize=5;
    if(windowSize===60&&metric==='main')windowSize=5;
    const g=groups.get(category), bar=el('div',null,'flowControls');
    for(const n of (metric==='main'?(g.type==='业务'?[1,5,10,20]:[1,5,10]):[1,5,10,20,60]))bar.append(btn(n+' 日',()=>{windowSize=n;render()},n===windowSize?'active':''));
    bar.append(btn(flowOrder?'返回逐股明细':'比较'+g.type+'板块',()=>{flowOrder=!flowOrder;render()}));
    panel.append(bar);
    const note=el('small',capital.notes[metric]+' 板块重叠勿加总。'+(metric==='main'?'20 日及逐日图为历史档案。准上市转引的东财口径数据按百元取整，可能有尾差。':''));
    const currency=metric==='south'?'港元':'元';
    function bars(rows,compare){
      const max=Math.max(1,...rows.map(r=>Math.abs(r.value||0)));
      const list=el('div',null,'netList');
      for(const r of rows){
        const b=btn(null,()=>{
          flowOrder=false;
          if(compare)choose(r.id);
          else {selected=r.id; render(); $('detail').scrollIntoView({block:'nearest'});}
        },r.id===selected?'current':'');
        const title=el('span',r.label),track=el('div',null,'zero');
        title.append(el('small',r.sub));
        if(r.value!=null){
          const fill=el('i',null,r.value>0?'in':'out');
          fill.style.width=Math.abs(r.value)/max*49+'%';
          track.append(fill);
          b.title=r.value.toLocaleString('zh-CN')+' '+currency;
        }
        b.append(title,track,el('b',money(r.value),cls(r.value)));list.append(b);
      }
      panel.append(el('div',(compare?'板块对比':'个股贡献')+' · 左侧为负，右侧为正','meta'),list);
    }
    if(flowOrder){
      const rows=[...groups.values()].filter(x=>x.type===g.type&&(x.type!=='市场'||x.members[0].endsWith('.HK')===selected.endsWith('.HK'))).map(x=>{
        const f=aggregate(x,windowSize,metric);
        return {id:x.id,label:x.name,value:f?.net_cny,sub:'覆盖 '+(f?.covered||0)+' / '+x.members.length};
      });
      panel.append(el('p','近 '+windowSize+' 个交易日 · 各板块已覆盖样本合计','summaryTitle'),note);
      bars(rows.sort((a,b)=>(b.value??-Infinity)-(a.value??-Infinity)),true);
      return;
    }
    const f=aggregate(g,windowSize,metric);
    if(!f){
      panel.append(el('p','当前分组没有完整的 '+windowSize+' 日'+metricsBySource[metric]+'记录。可换窗口或资金口径。','empty'),note);
      priceTable(panel,g);
      return;
    }
    const sum=el('div',null,'summary'),left=el('div'),right=el('div');
    left.append(el('small',(f.start?f.start+' 至 ':'截至 ')+f.end+' · '+currency),el('h2',money(f.net_cny),cls(f.net_cny)));
    const amounts=Object.values(f.by_symbol_cny);
    right.append(el('strong','覆盖 '+f.covered+' / '+f.members+' 只'),el('small','正值 '+amounts.filter(x=>x>0).length+' 只 · 负值 '+amounts.filter(x=>x<0).length+' 只'));
    sum.append(left,right);
    panel.append(sum);
    if(f.covered<f.members)panel.append(el('div','仅为已覆盖股票合计，缺少 '+(f.members-f.covered)+' 只，不能代表全板块。','warning'));
    if(f.daily_cny&&windowSize>1){
      const daily=el('div',null,'dailyBars'),value=el('div',null,'meta');
      const max=Math.max(...f.daily_cny.map(Math.abs),1);
      f.daily_cny.forEach((v,i)=>{
        const label=f.dates[i]+'　'+money(v);
        const b=btn(null,()=>{value.textContent=label});
        const mark=el('i',null,v>=0?'in':'out');
        mark.style.height=Math.abs(v)/max*45+'%';
        b.setAttribute('aria-label',label);b.title=label;
        b.onmouseenter=b.onfocus=()=>{value.textContent=label};
        b.append(mark);
        if(windowSize===5||(windowSize<=20&&[0,5,10,15,19].includes(i)))b.append(el('small',f.dates[i].slice(5)));
        daily.append(b);
      });
      value.textContent='逐日净额 · '+f.end+'　'+money(f.daily_cny.at(-1));
      panel.append(value,daily);
    }
    if(!f.daily_cny&&windowSize>1)panel.append(el('small','仅有区间汇总，逐日数据不完整。'));
    if(f.daily_refs?.length){
      const refs=el('div',null,'tags');refs.append(el('small','逐日补充来源'));
      for(const id of f.daily_refs){
        const s=id.slice(6);
        refs.append(external(stockName(s),dataSources.get(id).url));
      }
      panel.append(refs);
    }
    priceTable(panel,g);
    const ids=g.type==='业务'?g.members:Object.keys(f.by_symbol_cny);
    const rows=ids.map(id=>({id,label:stocks.get(id).name,sub:id,value:f.by_symbol_cny[id]}));
    panel.append(note);
    bars(rows.sort((a,b)=>(b.value??-Infinity)-(a.value??-Infinity)),false);
  }
  const linksByType={SUPPLIES:'供需',COMPETES_WITH:'竞争对手',QUALIFIED:'入围或定点',BID_WON:'项目中标',PARTNERS_WITH:'合作',VALIDATED_BY:'验证或适配',ADOPTED_BY:'方案采用',PEER:'披露同行'};
  let dataSources;
  let originalStudy, expandedStudy, pool=params.get('pool')==='original'?'original':'expanded';
  let linksData=[],calendar=[],study,edgeId='',pickedEvent='',kind='政策',mineOnly=false,lag='next',point=-1;
  const chainNames=new Map(),chainListings=new Map();
  const stockName=id=>chainNames.get(id)||stocks.get(id)?.name||id;
  function external(label,href){
    const a=el('a',label+' ↗');a.href=href;a.target='_blank';a.rel='noopener noreferrer';return a;
  }
  function prepareStudy(data){
    for(const n of data.graph.nodes)if(n.id.startsWith('issuer:')){
      chainNames.set(n.id.slice(7),n.label);
      const hk=n.properties.cross_listing;
      if(hk)chainListings.set(hk.hk_symbol,hk.issuer);
    }
    originalStudy=data.rotation;
    expandedStudy=data.expanded_rotation;
    study=pool==='expanded'&&expandedStudy?expandedStudy:originalStudy;
    const src=dataSources=new Map(data.graph.sources.map(s=>[s.id,s]));
    const ev=new Map(data.graph.nodes.filter(n=>n.type==='Event').map(n=>[n.id,{...n.properties,companies:[]}]));
    for(const e of data.graph.edges){
      if(Object.hasOwn(linksByType,e.type))linksData.push({...e,from:e.source.slice(7),to:e.target.slice(7),ref:src.get(e.source_ids[0])});
      if(ev.has(e.source))ev.get(e.source).companies.push(e);
    }
    calendar=[...ev.values()].sort((a,b)=>b.day.localeCompare(a.day));
  }
  function presets(panel){
    const row=el('div',null,'tags');
    row.append(el('small','示例公司'));
    for(const s of ['002334.SZ','002335.SZ','688262.SH','600941.SH','603893.SH'])row.append(btn(stockName(s),()=>choose(s)));
    panel.append(row);
  }
  let chainSince='',includeLowConfidence=true;
  const isLow=e=>e.confidence==='low';
  function confidenceBadge(low){
    const badge=el('span',low?'低置信度':'普通置信度',low?'chainGrade low':'chainGrade');
    badge.title=low?'含自动提取的表格记录':'来自原文选取的关系';
    return badge;
  }
  function supplyView(panel,focus=chainListings.get(selected)||selected){
    const redraw=()=>{panel.replaceChildren();supplyView(panel,focus)};
    function jump(id){
      edgeId='';
      if(stocks.has(id))choose(id);
      else {panel.replaceChildren();supplyView(panel,id)}
    }
    const dated=linksData.filter(e=>e.available_at>=chainSince);
    const lowCount=dated.filter(isLow).length;
    const all=includeLowConfidence?dated:dated.filter(e=>!isLow(e));
    const ids=[...new Set(all.flatMap(e=>[e.from,e.to]))];
    const hk=chainListings.get(selected)===focus;
    const orgs=ids.filter(id=>id.startsWith('org:')).length;
    const poolIds=new Set([...filings.keys()].map(key=>key.split('/')[0]));
    const supply=all.filter(e=>e.type==='SUPPLIES');
    const buyers=new Set(supply.map(e=>e.to)), sellers=new Set(supply.map(e=>e.from));
    const covered=[...poolIds].filter(id=>buyers.has(id)||sellers.has(id));
    const both=covered.filter(id=>buyers.has(id)&&sellers.has(id));
    const rows=all.filter(e=>e.from===focus||e.to===focus)
      .sort((a,b)=>b.available_at.localeCompare(a.available_at));
    const upstream=rows.filter(e=>e.type==='SUPPLIES'&&e.to===focus);
    const downstream=rows.filter(e=>e.type==='SUPPLIES'&&e.from===focus);
    const rest=rows.filter(e=>e.type!=='SUPPLIES');
    const controls=el('div',null,'chainControls');
    const list=el('select'), period=el('select');
    list.setAttribute('aria-label','浏览有披露关系的企业和机构');
    period.setAttribute('aria-label','筛选关系披露日期');
    const search=el('input');
    search.type='search';
    search.placeholder='输入公司、机构或证券代码';
    search.setAttribute('aria-label','搜索产业链主体');
    const directory=ids.map(id=>({id,label:stockName(id)+(stocks.has(id)?' · '+id:''),key:normalize(stockName(id)+id)}));
    const connected=new Set(ids);
    for(const [id,a] of chainListings){
      if(connected.has(a))directory.push({id,label:stockName(id)+' · '+id+'（同一发行人）',key:normalize(stockName(id)+id)});
    }
    const compare=new Intl.Collator('zh').compare;
    directory.sort((a,b)=>compare(a.label,b.label));
    function options(){
      const q=normalize(search.value);
      const matches=q?directory.filter(r=>r.key.includes(q)):directory;
      list.replaceChildren(new Option(q?'匹配 '+matches.length+' 项':'浏览全部 '+ids.length+' 个主体',''));
      const items=document.createDocumentFragment();
      for(const r of matches)items.append(new Option(r.label,r.id));
      list.append(items);
    }
    search.oninput=options;
    search.onkeydown=e=>{if(e.key==='Enter'&&list.options.length===2)jump(list.options[1].value)};
    options();
    list.onchange=()=>{if(list.value)jump(list.value)};
    for(const [name,value] of [['全部披露年份',''],['2025 年起','2025-01-01'],['2026 年起','2026-01-01']]){
      period.add(new Option(name,value,false,value===chainSince));
    }
    period.onchange=()=>{chainSince=period.value;edgeId='';redraw()};
    const grade=el('select');
    grade.setAttribute('aria-label','筛选关系置信度');
    grade.add(new Option('全部置信度','all',false,includeLowConfidence));
    grade.add(new Option('隐藏低置信度','standard',false,!includeLowConfidence));
    grade.onchange=()=>{includeLowConfidence=grade.value==='all';edgeId='';redraw()};
    controls.append(search,list,period,grade);
    if(focus!==selected&&!hk)controls.append(btn('返回 '+stockName(selected),()=>jump(selected)));
    panel.append(controls,el('small','当前范围 · '+(ids.length-orgs)+' 个证券代码、'+orgs+' 个其他主体，共 '+all.length+' 条关系。'
      +(includeLowConfidence?'其中 '+lowCount+' 条为低置信度（表格自动提取）。':'已隐藏 '+lowCount+' 条低置信度关系。')));
    if(hk)panel.append(el('p',selected+' 与 '+focus+' 对应同一发行人，下方展示企业层面披露。','chainNotice'));
    const scope=el('details',null,'chainScope');
    scope.append(el('summary','财报样本 '+poolIds.size+' 家 · 有供需记录 '+covered.length+' 家 · 上下游均有记录 '+both.length+' 家'),
      el('small','证券名录可自选 '+stocks.size.toLocaleString('en-US')+' 个代码。上方可查财报样本以外的交易对方。以下公司两侧均有点名披露。'));
    const examples=el('div',null,'tags');
    for(const id of both)examples.append(btn(stockName(id),()=>jump(id)));
    scope.append(examples);
    panel.append(scope);
    if(!rows.length){
      panel.append(el('p',stockName(focus)+'在当前范围内暂无点名披露。未披露不代表没有交易。','empty'));
      if(!includeLowConfidence&&dated.some(e=>e.from===focus||e.to===focus))
        panel.append(btn('显示低置信度关系',()=>{includeLowConfidence=true;redraw()}));
      if(chainSince)panel.append(btn('查看全部年份',()=>{chainSince='';redraw()}));
      presets(panel);
      return;
    }
    let current=rows.find(e=>e.id===edgeId)||upstream[0]||downstream[0]||rest[0];
    const partner=e=>e.from===focus?e.to:e.from;
    const box=el('blockquote',null,'proof');
    const cards=new Map();
    function inspect(e){
      edgeId=e.id;current=e;
      for(const [id,b] of cards)b.classList.toggle('picked',id===e.id);
      box.replaceChildren();
      const title=stockName(e.from)+(e.directed?' → ':' ↔ ')+stockName(e.to);
      const jumpRow=el('div',null,'tags');
      jumpRow.append(external(e.available_at+' · '+e.ref.title+' · 第 '+e.ref.page+' 页',e.ref.url),
        btn('查看 '+stockName(partner(e))+' 的关系 →',()=>jump(partner(e))));
      const tag=e.extraction==='rank'?'前五名表格 · 自动提取 · 排名按披露方口径':e.extraction==='related'?'关联交易表 · 自动提取':'原文摘录';
      box.append(confidenceBadge(isLow(e)),el('strong',linksByType[e.type]+'　'+title),el('p',e.product),
        el('small',tag+(e.extraction==='related'?'，含比较期，金额与期间以原表为准':'')),
        el('p',e.evidence,'excerpt'),jumpRow);
    }
    function card(e,sub){
      const b=btn(stockName(partner(e)),()=>{inspect(e);if(box.getBoundingClientRect().bottom>innerHeight||box.getBoundingClientRect().top<0)box.scrollIntoView({block:'nearest'})});
      const year=e.available_at.slice(0,4);
      if(e.extraction==='rank'){
        const rank=e.product.split(' · ').at(-1);
        sub=e.reporter===focus?sub:(e.to===focus?'对方销售额':'对方采购额')+' · '+rank;
      }
      b.append(el('small',(year<'2025'?'历史 · ':'')+year+' 披露 · '+sub,year<'2025'?'older':''));

      if(isLow(e))b.append(confidenceBadge(true));
      cards.set(e.id,b);
      return b;
    }
    if(upstream.length||downstream.length){
      const graph=el('div',null,'supply');
      for(const [text,items] of [['上游 · 供应商',upstream],['',null],['下游 · 客户',downstream]]){
        const col=el('div');
        if(!items){
          col.append(el('strong',stockName(focus)),el('small',stocks.has(focus)?focus:'披露机构'));
        }else{
          col.append(el('b',text+' '+items.length));
          const stack=el('div',null,'counterparties');
          for(const e of items)stack.append(card(e,e.product.replace('（2026上半年）','')));
          if(!items.length)stack.append(el('small','暂无点名供需披露'));
          col.append(stack);
        }
        graph.append(col);
      }
      panel.append(graph);
    }else{
      panel.append(el('p',stockName(focus)+'仅有以下非供需披露，尚未查到点名供应商或客户。','empty'));
    }
    panel.append(box);
    for(const [title,items] of [
      ['中标、入围与技术合作',rest.filter(e=>!['PEER','COMPETES_WITH'].includes(e.type))],
      ['竞争与同行比较',rest.filter(e=>['PEER','COMPETES_WITH'].includes(e.type))]
    ]){
      if(!items.length)continue;
      const other=el('div',null,'otherEdges');
      for(const e of items)other.append(card(e,linksByType[e.type]));
      panel.append(el('b',title+' · '+items.length),other);
    }
    inspect(current);
    const paths=[],outgoing=new Map();
    for(const edge of supply){
      if(!outgoing.has(edge.from))outgoing.set(edge.from,[]);
      outgoing.get(edge.from).push(edge);
    }
    for(const a of supply)for(const b of outgoing.get(a.to)||[]){
      if(a.to===b.from&&a.from!==b.to&&[a.from,a.to,b.to].includes(focus))paths.push([a,b]);
    }
    if(paths.length){
      const group=el('details',null,'paths');
      group.append(el('summary','两跳供需路径 · '+paths.length+' 条'),
        el('small','路径取两段关系中较低的置信度。点击年份可查看各段披露原页。'));
      let offset=0;
      const more=btn('再看 30 条',appendNext);
      function appendNext(){
        more.remove();
        for(const [a,b] of paths.slice(offset,offset+30)){
          const path=el('div');
          const ref=e=>external(e.available_at.slice(0,4)+' →',e.ref.url);
          path.append(btn(stockName(a.from),()=>jump(a.from)),ref(a),btn(stockName(a.to),()=>jump(a.to)),
            ref(b),btn(stockName(b.to),()=>jump(b.to)));
          if(isLow(a)||isLow(b))path.append(confidenceBadge(true));
          group.append(path);
        }
        offset+=30;
        if(offset<paths.length)group.append(more);
      }
      group.ontoggle=()=>{if(group.open&&!offset)appendNext()};
      panel.append(group);
    }
    panel.append(el('small','供需箭头从供应方指向客户。品牌或集团可能涉及子公司和渠道。披露年份不代表持续供货，两段交易也未必是同一笔订单。'));
    if(focus===selected||hk){
      const actions=el('div',null,'tags');
      actions.append(btn('查看本公司事件',()=>{mineOnly=true;kind='全部';pickedEvent='';tabChange('events')}));
      panel.append(actions);
    }
    presets(panel);
  }
  function timingView(panel){
    if(expandedStudy && !selected.endsWith('.HK')){
      if(!metric&&study.sectors.some(s=>'biz:'+s.id===category))metric='main';
      const scope=el('div',null,'tags');
      for(const [key,title] of [['original','原 38 股 · 60 日'],['expanded','扩展 99 股 · 20 日']]){
        const b=btn(title,()=>{
          pool=key;
          study=pool==='expanded'?expandedStudy:originalStudy;
          point=-1;metric='main';render();
        },pool===key&&metric==='main'?'picked':'');
        b.setAttribute('aria-pressed',String(pool===key&&metric==='main'));
        scope.append(b);
      }
      scope.prepend(el('small','主力研究样本'));
      panel.append(scope);
    }
    sourcePicker(panel,true);
    priceTable(panel,groups.get(category));
    const main=metric==='main', block=capital[metric];
    const set=main?study.sectors.find(s=>'biz:'+s.id===category):block.timing[category];
    const menu=el('select');
    menu.setAttribute('aria-label','轮动研究业务');
    menu.add(new Option('选择有连续资金记录的板块',''));
    if(main)for(const s of study.sectors)menu.add(new Option(s.label,'biz:'+s.id,false,s===set));
    else for(const [id,item] of Object.entries(block.timing))menu.add(new Option(groups.get(id).name,id,false,item===set));
    menu.onchange=()=>{if(menu.value){point=-1;choose(menu.value)}};
    const head=el('div',null,'relationHead');
    head.append(el('strong','资金与涨跌的时间关系'),menu);panel.append(head);
    if(!set){
      panel.append(el('p','当前口径下不足 3 只可比样本。可切换资金口径，或展开多周期排名查看板块表现。','empty'));
      return;
    }
    const rows=set.rows;
    const stats=el('div',null,'statRow');
    for(const [k,t] of [['same','当日'],['next','下期'],['five','随后 5 期']]){
      const x=set.stats[k];
      const b=btn(null,()=>{lag=k;timingViewReset()},lag===k?'picked':'');
      b.append(el('small',t+' · '+x.n+' 组'),el('strong',x.r==null?'—':x.r.toFixed(3)),
        el('small','正值 '+x.in_n+' 日　均涨跌 '+pct(x.in_mean)),el('small','负值 '+x.out_n+' 日　均涨跌 '+pct(x.out_mean)));
      stats.append(b);
    }
    function timingViewReset(){point=-1;render()}
    panel.append(el('p',rows[0].day+' 至 '+rows.at(-1).day+' · Pearson 相关系数','meta'),stats);
    const valid=rows.filter(x=>x[lag]!=null);
    if(!valid.length)return;
    const idx=point>=0&&point<valid.length?point:valid.length-1;
    const header=el('div',null,'observation');
    const labels=[metric==='south'?'持股变动估值':metricsBySource[metric],lag==='same'?'当日涨跌':lag==='next'?'下期涨跌':'随后 5 期涨跌'];
    const bars=el('div',null,'pairChart');
    const mx=Math.max(...valid.map(x=>Math.abs(x.flow)),1);
    const my=Math.max(...valid.map(x=>Math.abs(x[lag])),0.01);
    function pick(i){
      point=i;const x=valid[i];
      header.replaceChildren(el('b',x.day),el('span',x.count+' 只 · '+money(x.flow)+(metric==='south'?'港元':'元'),cls(x.flow)),el('span',labels[1]+' '+pct(x[lag]),cls(x[lag])));
      Array.from(bars.children).forEach((b,j)=>b.classList.toggle('reading',i===j));
    }
    valid.forEach((x,i)=>{
      const b=btn(null,()=>pick(i));
      b.onmouseenter=b.onfocus=()=>pick(i);
      b.title=x.day+' · '+money(x.flow)+' / '+pct(x[lag]);b.setAttribute('aria-label',b.title);
      for(const [value,max,y] of [[x.flow,mx,25],[x[lag],my,75]]){
        const mark=el('i',null,value>0?'in':'out'),height=Math.abs(value)/max*22;
        mark.style.top=(value>0?y-height:y)+'%';mark.style.height=height+'%';b.append(mark);
      }
      bars.append(b);
    });
    const axes=el('div',null,'axes');labels.forEach(t=>axes.append(el('small',t)));
    const plot=el('div',null,'researchPlot');plot.append(axes,bars);pick(idx);
    const range=el('div',null,'cap');range.append(el('span',valid[0].day),el('span','红正 · 绿负'),el('span',valid.at(-1).day));
    panel.append(header,plot,range,el('small',main?study.basis:capital.notes[metric]+capital.basis));
    if(!main)return;
    panel.append(el('h3','近 5 日净流入占比最高的板块'));
    const rank=el('div',null,'leaders');
    for(const r of study.leaders.slice(-5).reverse()){
      const row=el('div',null,'tags');row.append(el('small',r.day+' · '+(r.breadth*100).toFixed(0)+'%'));
      for(const k of r.leaders)row.append(btn(groups.get('biz:'+k).name,()=>{point=-1;choose('biz:'+k)}));rank.append(row);
    }
    panel.append(rank);
  }
  function eventView(panel){
    const tabs=el('div',null,'flowControls');
    for(const t of ['全部','政策','财报','技术'])tabs.append(btn(t,()=>{kind=t;pickedEvent='';render()},kind===t?'active':''));
    tabs.append(btn('仅看 '+stockName(selected),()=>{mineOnly=!mineOnly;pickedEvent='';render()},mineOnly?'active':''));
    panel.append(tabs);
    const rows=calendar.filter(v=>(kind==='全部'||v.kind===kind)&&(!mineOnly||v.companies.some(h=>h.symbol===selected)));
    if(!rows.length){panel.append(el('p','该条件暂无事件。可切换事件类型或关闭公司筛选。','empty'));return}
    const current=rows.find(v=>v.id===pickedEvent)||rows[0];
    const menu=el('select',null,'eventSelect');menu.setAttribute('aria-label','事件时间线');
    for(const e of rows)menu.add(new Option(e.day+' · '+e.kind+' · '+e.title,e.id,false,current===e));
    menu.onchange=()=>{pickedEvent=menu.value;render()};
    const policy=current.kind==='政策';
    const summary=el('blockquote',null,'proof');
    summary.append(el('b',current.title),el('p',current.summary),external((policy?'成文 '+current.occurred+'　':'')+'公开 '+current.day+' · 原始资料',current.url));
    panel.append(menu,summary,el('p',policy?'政策 → 当日已披露业务 → 相关公司':'事件 → 直接披露或参与公司','summaryTitle'));
    const count=current.companies.length;
    panel.append(el('small',count+' 家 · '+(policy?'主题匹配不代表入选或受益。':'')+'涨跌按披露后首个交易日收盘至其后第 5 个交易日，缺价留空，不能归因于事件。'));
    const valid=current.companies.filter(c=>c.move);
    if(valid.length){
      const m=valid[0].move;
      const avg=valid.reduce((n,c)=>n+c.move.pct,0)/valid.length;
      const box=el('div',null,'summary');
      const a=el('div'),b=el('div');
      a.append(el('small','有报价的关联公司 · '+valid.length+' / '+count+' 家'),el('h2',pct(avg),cls(avg)));
      b.append(el('small',m.provider+'同期样本等权 · '+m.n+' 家'),el('h2',pct(m.benchmark),cls(m.benchmark)));
      box.append(a,b);
      panel.append(box);
    }
    for(const hit of current.companies){
      const line=el('div',null,'eventHit');
      const reasons=el('div');
      for(const r of hit.reasons)reasons.append(r.url?external(r.label+' · 第 '+r.page+' 页',r.url):el('small',r.label));
      const pick=btn(stockName(hit.symbol),()=>{pickedEvent=current.id;choose(hit.symbol)},hit.symbol===selected?'picked':'');
      pick.append(el('small',hit.symbol));
      const move=el('div',hit.move?pct(hit.move.pct):'未覆盖',cls(hit.move?.pct));
      if(hit.move)move.append(el('small',hit.move.start.slice(5)+' 至 '+hit.move.end.slice(5)));
      line.append(reasons,pick,move);
      panel.append(line);
    }
    panel.append(el('small','每家公司保留最近一条有业务证据的财报。优先用同花顺前复权快照，较早区间用腾讯原研究池。同期样本含关联公司，样本池有事后选样偏差。'));
  }
  let capitalRequest=null, capitalError=false;
  function ensureCapital(panel){
    if(capital.margin.series && capital.south.series)return true;
    if(capitalError){
      panel.append(el('p','资金历史暂时没加载成功，其他页面仍可使用。'));
      panel.append(btn('重试',()=>{capitalError=false;showLayer()}));
      return false;
    }
    panel.append(el('p','正在加载资金历史…'));
    if(!capitalRequest){
      capitalRequest=fetch('/api/market-capital').then(r=>{
        if(!r.ok)throw Error('capital');
        return r.json();
      }).then(data=>{
        // Do not present a newer daily snapshot as part of the old one.
        for(const k of ['margin','south']){
          const local=capital[k].days, remote=data[k].days;
          if(JSON.stringify(local)!==JSON.stringify(remote))throw Error('snapshot changed');
        }
        Object.assign(capital,{margin:data.margin,south:data.south});
      }).catch(()=>{capitalError=true}).finally(()=>{capitalRequest=null;render()});
    }
    return false;
  }
  function showLayer(){
    networkObserver?.disconnect();
    const panel=$('layer'),tabs=$('views'),list=mode==='members';
    tabs.replaceChildren();panel.replaceChildren();
    for(const [id,name] of [['members','成分股票'],['relations','板块关联'],['flows','资金流向'],['chain','产业链'],['timing','板块轮动'],['events','事件驱动']]){
      const b=btn(name,()=>tabChange(id),mode===id?'active':'');
      b.setAttribute('aria-pressed',String(mode===id));tabs.append(b);
    }
    $('chart').hidden=!list;$('pager').hidden=!list||groups.get(category).members.length<=8;
    panel.hidden=list;
    if(!list)$('group').querySelector('.cap span').textContent='收盘快照 · 非实时';
    if(mode==='relations')relationView(panel);
    if(mode==='flows' && ensureCapital(panel))flowView(panel);
    if(mode==='chain')supplyView(panel);
    if(mode==='timing' && ensureCapital(panel))timingView(panel);
    if(mode==='events')eventView(panel);
    if(list)connectors();
    if(location.protocol.startsWith('http')){
      const url=new URL(location.href);
      url.searchParams.set('tab',mode);
      if(category.startsWith('biz:'))url.searchParams.set('sector',category.slice(4));
      else url.searchParams.delete('sector');
      url.searchParams.set('symbol',selected);
      url.searchParams.set('group',category);
      if(metric)url.searchParams.set('metric',metric);
      window.history.replaceState(null,'',url);
    }
    page=Math.floor(groups.get(category).members.indexOf(selected)/8);
  }
  function detail(){
    const s=stocks.get(selected),h=history.get(selected)||{},d=$('detail');
    const heading=el('div',null,'heading');
    heading.append(el('h3',s.name),el('small',s.symbol+' · '+s.currency+' · '+s.quote_day+(s.stale?' 暂无更新':'')),star(selected,true));
    const metrics=el('div',null,'metrics');
    const hk=selected.endsWith('.HK'),cash=capital.main.main[selected]?.[1],secondary=hk?'south':'margin';
    const proxy=aggregate({members:[selected]},5,secondary);
    const price=s.quote_day===capital.main.price_day&&s.check?h.pct??capital.main.momentum[selected]?.[3]:capital.main.momentum[selected]?.[3];
    for(const [key,val,x] of [['收盘价',s.close.toFixed(selected.endsWith('.HK')?3:2)],['当日涨跌',s.stale?'未更新':s.suspended?'停牌':pct(s.day_pct),s.day_pct],['20 日涨跌',price==null?'未覆盖':pct(price),price],[cash!=null?'5 日主力净额':'5 日'+metricsBySource[secondary],money(cash??proxy?.net_cny),cash??proxy?.net_cny]]){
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
    const line=el('div',null,'tags');
    if(cash!=null)line.append(btn('主力 · '+capital.main.day+' · '+money(cash)+'元',()=>{windowSize=5;metric='main';tabChange('flows')}));
    if(proxy)line.append(btn(metricsBySource[secondary]+' · '+proxy.end+' · '+money(proxy.net_cny)+(hk?'港元':'元'),()=>{windowSize=5;metric=secondary;tabChange('flows')}));
    if(line.childNodes.length)d.append(el('small','近 5 期资金 · 各口径单独统计'),line);
    if(capital.partial[selected]!=null)d.append(el('small',(capital.partial_day||'2026-12-11')+' 沪市已披露单日融资净买入 '+money(capital.partial[selected])+'元，未并入跨市场统计。'));
    const trades=capital.active[selected];
    if(trades?.length){
      const list=el('details',null,'rotTable');
      list.append(el('summary','港股通十大活跃榜 · '+trades.length+' 次上榜'),el('small','只统计该通道上榜当日的成交净买入，未上榜不计零。'));
      for(const [day,ch,rank,net] of trades)list.append(el('p',day+(ch==='002'?'　沪港通':'　深港通')+' · 第 '+rank+' 名 · '+money(net)+'港元'));
      d.append(list);
    }
    if(quoteSymbol!==selected)resetQuote();
    if(s.check){
      const ok=s.close===s.check.close&&s.day_pct===s.check.day_pct;
      const note=el('div',null,'meta');
      note.append(el('span','同花顺日线交叉核对 · 收盘 '+s.check.close.toFixed(2)+' / 涨跌 '+pct(s.check.day_pct)+(ok?'　✓ 一致':'　存在差异')));
      if(h.provider)note.append(el('span','　·　20 日涨跌用'+h.provider));
      d.append(note);
    }
    if(mode==='relations'&&$('layer').querySelector('.evidence'))return;
    const evidence=filings.get(selected+'/'+category)||filings.get(selected+'/'+s.groups.find(id=>id.startsWith('biz:')));
    if (evidence){
      const quote=el('blockquote'),link=el('a',evidence.title+' · 第 '+evidence.page+' 页 ↗');
      link.href=evidence.url;link.target='_blank';link.rel='noopener noreferrer';
      quote.append(link,el('p',evidence.quote));d.append(quote);
    } else d.append(el('small','尚未收录对应的财报业务证据。'));
  }
  function render(){catalog();chart();showLayer();detail()}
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
    const data=offline?JSON.parse(offline.textContent):await fetch('/api/market-explorer?compact=true').then(r=>{if(!r.ok)throw Error('快照不可用，请核对研究日期和数据目录');return r.json()});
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
    const initial='biz:'+params.get('sector');
    const focus=params.get('symbol');
    const group=params.get('group');
    if(groups.has(group))category=group;
    else if(groups.has(initial))category=initial;
    $('workspace').hidden=false;choose(stocks.has(focus)?focus:groups.has(group)?group:groups.has(initial)?initial:selected,false);
    new ResizeObserver(connectors).observe($('chart'));
  }
  // Only the initialized view has an import/export target. A fresh reload also
  // resets any maps that were partially populated before a malformed response.
  $('export').disabled=$('import').disabled=true;
  start().then(()=>{
    $('export').disabled=$('import').disabled=false;
  }).catch(()=>{
    $('date').textContent='快照不可用';
    $('workspace').hidden=$('quotes').hidden=true;
    $('notice').replaceChildren('市场快照读取失败，请检查本地服务、研究日期和数据目录。 ',
      btn('重新加载',()=>location.reload()));
  });
})();
