"""Dated evidence for company relationships, events and flow/return observations."""
from bisect import bisect_right
from collections import defaultdict
import json
from statistics import correlation, StatisticsError, mean


def load(view, file):
    return json.loads((view.data/file).read_text('utf8'))


def chains(view):
    # Confidence describes the extraction method, not the probability of ongoing trade.
    # Original records predate the basis field and are curated.
    rows = [e for e in load(view, 'chain_evidence.json') if e['day'] <= view.days[-1]]
    for row in rows:
        row['confidence'] = 'standard' if row.get('basis', 'curated') == 'curated' else 'low'
    return rows


def cross_listings(view):
    data = load(view, 'chain_cross_listings.json')
    return data['aliases'] if view.days[-1] >= data['as_of'] else {}


def chain_identity(view, symbol, rows):
    """Resolve names only from known issuers and evidence visible at the cutoff."""
    from market_catalog import expanded_graph
    companies = expanded_graph(view.data).companies
    names = {s: c['name'] for s,c in companies.items()}
    participants = {r[k]: r[k+'_name'] for r in rows for k in ('source','target')}
    names.update(participants)
    query = symbol.strip().upper()

    def match(options):
        hits = [s for s,name in options.items()
                if query in (s.upper(), s.split('.')[0].upper(), name.upper())]
        if len(hits)>1:
            raise ValueError('有多个匹配，请指定代码或完整实体 ID')
        return hits[0] if hits else None

    aliases = {s:r for s,r in cross_listings(view).items() if r['issuer'] in participants}
    alias = match({s:r['hk_name'] for s,r in aliases.items()})
    start = match(names)
    if start is None and alias:
        start = aliases[alias]['issuer']
    else:
        alias = None
    if not start:
        directory = load(view,'market_directory.json')
        if directory['as_of'] <= view.days[-1]:
            listing = {r['symbol']:r['name'] for r in directory['stocks']}
            start = match(listing)
            if start:
                names[start] = listing[start]
    if not start:
        raise ValueError('未匹配到公司，请提供证券代码、准确名称或已披露机构 ID')
    return start, names, alias


def company_paths(view, symbol, depth=2, since='', path_offset=0, path_limit=100,
                  include_low_confidence=True):
    from datetime import date
    if path_offset < 0 or not 1 <= path_limit <= 500:
        raise ValueError('两跳路径偏移量须非负，单次返回 1 至 500 条')
    if depth not in (1,2):
        raise ValueError('支持一跳或两跳')
    if since:
        since = date.fromisoformat(since).isoformat()
        if since > view.days[-1]:
            raise ValueError('披露起始日不能晚于查询截止日')
    visible = chains(view)
    start, labels, alias = chain_identity(view,symbol,visible)
    rows = [r for r in visible if r['day'] >= since and
            (include_low_confidence or r['confidence'] == 'standard')]
    direct = sorted((r for r in rows if start in (r['source'],r['target'])),
                    key=lambda r:r['day'],reverse=True)
    suppliers = [r['source'] for r in direct if r['type']=='SUPPLIES' and r['target']==start]
    customers = [r['target'] for r in direct if r['type']=='SUPPLIES' and r['source']==start]
    paths = []
    total = 0
    if depth == 2:
        outgoing = defaultdict(list)
        for r in rows:
            if r['type']=='SUPPLIES':
                outgoing[r['source']].append(r)
        for a in rows:
            if a['type']!='SUPPLIES':
                continue
            for b in outgoing.get(a['target'],()):
                ids = [a['source'],a['target'],b['target']]
                if start in ids and len(set(ids))==3:
                    if path_offset <= total < path_offset + path_limit:
                        confidence = 'low' if 'low' in (a['confidence'], b['confidence']) else 'standard'
                        paths.append(dict(symbols=ids, evidence=[a,b], confidence=confidence))
                    total += 1
    names = {s:labels[s] for s in {start} |
             {r[k] for r in direct for k in ('source','target')} |
             {s for p in paths for s in p['symbols']}}
    ids = {r[k] for r in rows for k in ('source','target')}
    orgs = sum(s.startswith('org:') for s in ids)
    return dict(as_of=view.days[-1],since=since,symbol=start,names=names,direct=direct,paths=paths,
                suppliers=suppliers,customers=customers,matched_hk_listing=alias,
                path_total=total,path_offset=path_offset,
                next_path_offset=path_offset+path_limit if path_offset+path_limit < total else None,
                include_low_confidence=include_low_confidence,
                coverage=dict(securities=len(ids)-orgs,organizations=orgs,relations=len(rows),
                              low_confidence=sum(r['confidence']=='low' for r in rows)),
                basis='自动提取为低置信度（low），原文选取为普通（standard）。两跳取较低等级。仅供需边参与路径。公司按披露的发行人、品牌或集团归集，可能涉及子公司。'
                      '历史披露不保证持续供货、同一订单或盈利传导。空结果表示当前筛选范围内暂无点名证据。')


POLICIES = [
    ('2026-09-21','2026-09-08','国家绿色算力设施推荐工作',
     '五部门组织绿色算力设施推荐。按数据中心、制冷和供电业务筛选相关样本，未认定入选。',
     'https://www.miit.gov.cn/jgsj/jns/gzdt/art/2026/art_ca5bc3edeff248dda5919a6d211489a5.html',
     ['data-center','data-center-cooling','liquid-cooling','ups']),
    ('2026-01-07','2025-12-25','“人工智能+制造”专项行动实施意见',
     '围绕制造业智能化，检索已披露的 AI 算力与大模型业务。企业名单为研究映射。',
     'https://www.miit.gov.cn/jgsj/kjs/wjfb/art/2026/art_5ea5b1663f264fcea69df0ab00d1f6f3.html',
     ['ai-chip','ai-server','llm']),
]
TECH = [
    ('000063.SZ',13,'6G 传输原型样机','中兴通讯披露与中国移动完成 6G 传输实验室测试并发布原型样机。','600941.SH'),
    ('688205.SH',10,'现网 1.2 Tb/s 传输试验','德科立披露与中国电信、长飞联合完成现网单波超长单跨传输试验。','601728.SH'),
]


def events(view, graph):
    cutoff = view.days[-1]
    eprices = load(view,'event_prices.json')['series']
    archive = load(view,'rotation.json')['series']
    old = {s:prices for s,prices in view.price.items() if s in view.graph.companies}
    result = []

    def performance(s, day):
        i = bisect_right(view.days,day)
        if i+5 >= len(view.days):
            return None
        start,end = view.days[i],view.days[i+5]
        for provider,series in [('同花顺',eprices),('腾讯',old)]:
            bars = series.get(s,{})
            if start not in bars or end not in bars:
                continue
            sample = [(p[end]/p[start]-1)*100 for p in series.values() if start in p and end in p]
            url = ('https://d.10jqka.com.cn/v6/line/hs_'+s[:6]+'/01/last.js'
                   if provider=='同花顺' else archive[s]['url'])
            return dict(start=start,end=end,pct=round((bars[end]/bars[start]-1)*100,4),
                        provider=provider,benchmark=round(mean(sample),4),n=len(sample),url=url)
        return None

    def record(key, kind, title, day, summary, url, affected, occurred=None):
        if not affected or day>cutoff:
            return
        hits=[dict(symbol=s,reasons=reasons,move=performance(s,day)) for s,reasons in sorted(affected.items())]
        result.append(dict(id=key,kind=kind,title=title,day=day,occurred=occurred,
                           summary=summary,url=url,companies=hits))

    for day, formed, title, text, url, categories in POLICIES:
        if day>cutoff:
            continue
        matched=defaultdict(list)
        for c in categories:
            for s, proof in graph.business_evidence(day,c).items():
                matched[s].append(dict(label=graph.categories[c]['label'],category=c,
                                       url=proof['url'],day=proof['available_at'],page=proof['page']))
        record('policy:'+day,'政策',title,day,text,url,matched,formed)
    reports={r['symbol']:r for r in load(view,'market_disclosures.json')['reports']}
    for s,p,title,text,other in TECH:
        report=reports[s]
        record('test:'+s,'技术',title,report['available_at'],text,report['url']+'#page='+str(p),
               {s:[dict(label='披露主体')],other:[dict(label='联合测试方')]})
    # Use the event's actual issuer; do not attach a later adopter to an earlier release.
    seed = load(view,'knowledge_graph.json')
    listed={e['source']:(e['target'][6:],e['disclosed_at']) for e in seed['edges'] if e['type']=='LISTED_AS'}
    src={s['id']:s for s in load(view,'sources.json')}
    for event in seed['events']:
        day = event['disclosed_at']
        companies={}
        for e in seed['edges']:
            if e['source']!=event['id'] or e['target'] not in listed or e['disclosed_at']>day:
                continue
            s,listing=listed[e['target']]
            if listing<=day:
                companies[s]=[dict(label='发布或适配主体')]
        choices=[src[k] for k in event['source_ids'] if k in src and src[k].get('published_at')
                 and src[k]['published_at'][:10]<=day]
        if not choices:
            continue
        record(event['id'],'技术',event['title'],day,event['summary'],choices[0]['url'],companies,event['event_at'])
    # Use the most recent business filing per company, not its fiscal period end.
    snapshot=graph.snapshot(cutoff)
    latest={}
    proof={r['id']:r for r in snapshot['sources']}
    for edge in snapshot['edges']:
        sym=edge['source'][7:]
        r=proof[edge['source_ids'][0]]
        if sym not in latest or r['available_at']>latest[sym][0]['available_at']:
            latest[sym]=(r,edge)
    for s,(r,edge) in latest.items():
        c=edge['target']
        label=graph.categories[c]['label']
        record('filing:'+s+':'+r['available_at'],'财报',graph.companies[s]['name']+' · '+label,
               r['available_at'],edge['evidence'],r['url'],
               {s:[dict(label='财报披露 · 第 '+str(r['page'])+' 页',category=c)]})
    return sorted(result,key=lambda r:r['day'],reverse=True)


def add_evidence(view, graph, nodes, edges, sources):
    names={n['properties']['symbol']:n['properties']['company_name']
           for n in load(view,'knowledge_graph.json')['nodes'] if n['type']=='Stock'}
    rows = chains(view)
    names.update({r[k]:r[k+'_name'] for r in rows for k in ('source','target')})

    def issuer(s):
        key='issuer:'+s
        if key not in nodes:
            label=graph.companies[s]['name'] if s in graph.companies else names[s]
            if s.startswith('org:'):
                nodes[key]=dict(id=key,type='Organization',label=label,properties=dict(entity_id=s))
            else:
                nodes[key]=dict(id=key,type='Company',label=label,properties=dict(symbol=s))
        return key

    aliases = {r['issuer']:dict(hk_symbol=s,**r) for s,r in cross_listings(view).items()}
    for r in rows:
        a,b=issuer(r['source']),issuer(r['target'])
        for k in ('source','target'):
            if r[k] in aliases:
                nodes['issuer:'+r[k]]['properties']['cross_listing'] = aliases[r[k]]
        sid='chain:'+r['reporter']+':'+r['day']+':'+str(r['page'])
        sources[sid]=dict(id=sid,title=r['title'],url=r['url'],page=r['page'],available_at=r['day'])
        if r.get('pdf_sha256'):
            sources[sid]['pdf_sha256']=r['pdf_sha256']
        edges.append(dict(id=f"{a}:{r['type']}:{b}",source=a,target=b,type=r['type'],source_ids=[sid],
                          directed=r['type'] not in ('PEER','COMPETES_WITH','PARTNERS_WITH'),available_at=r['day'],
                          evidence=r['quote'],product=r['product'],reporter=r['reporter'],
                          extraction=r.get('basis','curated'),confidence=r['confidence']))
    for ev in events(view,graph):
        eid=ev['id']
        sid='ref:'+eid
        nodes[eid]=dict(id=eid,type='Event',label=ev['title'],properties={k:v for k,v in ev.items() if k!='companies'})
        sources[sid]=dict(id=sid,title=ev['title'],url=ev['url'],available_at=ev['day'])
        for hit in ev['companies']:
            target=issuer(hit['symbol'])
            refs=[sid]
            if ev['kind']=='政策':
                for reason in hit['reasons']:
                    rid=sid+':'+hit['symbol']+':'+reason['category']
                    sources[rid]=dict(id=rid,title=reason['label'],url=reason['url'],available_at=reason['day'],page=reason['page'])
                    refs.append(rid)
            edges.append(dict(id=eid+'->'+target,source=eid,target=target,
                              type='THEMATIC_EXPOSURE' if ev['kind']=='政策' else 'DISCLOSED_EVENT',
                              source_ids=refs,available_at=ev['day'],**hit))


def summarize(rows, key):
    valid = [r for r in rows if r[key] is not None]
    inflow = [r[key] for r in valid if r['flow']>0]
    outflow = [r[key] for r in valid if r['flow']<0]
    try:
        rho = round(correlation([r['flow'] for r in valid],[r[key] for r in valid]),4)
    except StatisticsError:
        rho = None
    return dict(n=len(valid),r=rho,in_n=len(inflow),out_n=len(outflow),
                in_mean=round(mean(inflow),4) if inflow else None,
                out_mean=round(mean(outflow),4) if outflow else None)


def rotation_study(view, pool="original"):
    from market_catalog import expanded_graph
    graph = expanded_graph(view.data)
    series = load(view,'flows.json')['series']
    if pool not in ("original", "expanded"):
        raise ValueError("pool 限 original 或 expanded")
    prices = view.price
    basis = '原38股资金池'
    start = None
    if pool == "expanded":
        extra = load(view, "main_supplement.json")
        series.update(extra)
        prices = view.expanded_prices()
        # Fix the common start to the archived window, never roll it back with as_of.
        start = max(min(row['net']) for row in series.values())
        basis = '扩展99股资金池，逐日补充数据按百元取整，仅用共同覆盖期。'
    by_sector=defaultdict(list)
    leaders=[]
    for i,d in enumerate(view.days):
        if not i or (start and d < start) or not any(d in r['net'] for r in series.values()):
            continue
        groups=defaultdict(list)
        for s, cats in graph.categories_at(d).items():
            if s in series:
                for c in cats:
                    groups[c].append(s)
        ranking=[]
        for c,stocks in groups.items():
            if len(stocks)<3 or any(d not in series[s]['net'] for s in stocks):
                continue
            def change(horizon):
                if i+horizon>=len(view.days):
                    return None
                left,right=(view.days[i-1],d) if not horizon else (d,view.days[i+horizon])
                if any(left not in prices[s] or right not in prices[s] for s in stocks):
                    return None
                return round(mean(prices[s][right]/prices[s][left]-1 for s in stocks)*100,4)
            values=[series[s]['net'][d] for s in stocks]
            row=dict(day=d,flow=sum(values),positive=sum(x>0 for x in values),count=len(values),
                     same=change(0),next=change(1),five=change(5),symbols=sorted(stocks))
            by_sector[c].append(row)
            ranking.append((row['positive']/row['count'],c))
        if ranking:
            top=max(x[0] for x in ranking)
            leaders.append(dict(day=d,breadth=top,leaders=sorted(c for b,c in ranking if b==top)))
    sectors=[]
    for c,rows in sorted(by_sector.items()):
        sectors.append(dict(id=c,label=graph.categories[c]['label'],rows=rows,
                            stats={k:summarize(rows,k) for k in ('same','next','five')}))
    return dict(as_of=view.days[-1],sectors=sectors,leaders=leaders,
                pool=pool, basis=basis+'按当日财报关系至少3只的业务组。比较当日主力净额与同期、随后1日和5日等权涨跌，未来缺价不补。领跑按净流入家数占比，并列保留。五日窗口重叠，相关不代表因果或可交易收益。')
