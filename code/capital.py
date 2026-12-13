"""Separate, dated panels for orders, margin trading and southbound holdings."""
from collections import defaultdict
import os
import json
from math import prod
from statistics import mean

from industry_study import summarize

LABELS = {'main': '主力净额', 'margin': '融资净买入', 'south': '港股通持股变动估值'}
NOTES = {
    'main': '东方财富大单与超大单净额，人民币。1、5、10 日为来源独立窗口，不由缺失日推算。',
    'margin': '融资买入额减偿还额，人民币。仅汇总窗口完整的证券，按沪深北共同披露日对齐。',
    'south': '港股通持股变动股数乘当日收盘价，港元估值。受结算、公司行动等影响，不等于成交净买入。'
}
LINKS = {'main':'https://data.eastmoney.com/zjlx/detail.html',
         'margin':'https://data.eastmoney.com/rzrq/detail/0.html',
         'south':'https://data.eastmoney.com/hsgtcg/StockStatistics.aspx'}


def load_capital(data, ceiling):
    release = data / 'daily/github.json'
    if release.exists() and os.getenv('FINGRAPH_DAILY')!='1':
        doc = json.loads(release.read_bytes())
        if doc['status']['checked'][:10] <= str(ceiling):
            return dict(doc['history'], main=doc['snapshot'], notes=NOTES, links=LINKS,
                        last=doc['status'], cloud=True)
    def load(name):
        path = data / name
        base = json.loads(path.read_bytes())
        live = data / 'daily' / name
        if live.exists():
            newer = json.loads(live.read_bytes())
            stamp = max(newer.get('day',''),newer.get('as_of',''),newer.get('price_day',''))
            if stamp <= str(ceiling) and stamp >= (base.get('day') or base['as_of']):
                return newer
        return base
    history = load('capital_history.json')
    snap = load('capital_snapshot.json')
    if max(history['as_of'], snap['day']) > str(ceiling):
        raise ValueError('资金快照晚于查询上限')
    status = data / 'daily/status.json'
    last = json.loads(status.read_bytes()) if status.exists() else None
    if last and last['checked'][:10]>str(ceiling):
        last=None
    return dict(history, main=snap, notes=NOTES, links=LINKS, last=last)


def attach_quotes(stocks, snap, base_day):
    for row in stocks:
        sym=row['symbol']
        hk=sym.endswith('.HK')
        day=snap.get('dates',{}).get('HK' if hk else 'A',snap['price_day'])
        row['quote_day']=base_day
        if day<=base_day:continue
        row.pop('check',None)
        quote=snap.get('quotes',{}).get(sym)
        if quote:
            row.update(close=quote[0],day_pct=quote[1],suspended=quote[1] is None,quote_day=day)
        else:
            row.update(day_pct=None,stale=True)


def archived_main(data, ceiling):
    """Fixed 20-day sums only. Do not roll the archive forward with a daily update."""
    snap = json.loads((data/'capital_snapshot.json').read_bytes())
    day = snap['day']
    if day > str(ceiling):
        raise ValueError("历史主力归档晚于查询上限")
    series = json.loads((data/'flows.json').read_bytes())['series']
    series.update(json.loads((data/'main_supplement.json').read_bytes()))
    days = sorted({d for item in series.values() for d in item['net'] if d <= day})[-20:]
    if len(days)!=20 or days[-1]!=day:
        raise ValueError("历史主力归档不足 20 日")
    return day, {s:sum(item['net'][d] for d in days) for s,item in series.items()
                 if all(d in item['net'] for d in days)}


def stock_metrics(selected, cap, archive=None):
    snap=cap['main']
    for stock in selected:
        sym=stock['symbol']
        stock['returns_pct']=dict(zip(('1','5','10','20','60'),snap['momentum'].get(sym,[])))
        stock['capital']={}
        if sym in snap['main']:
            stock['capital']['main']=dict(day=snap['day'],unit='CNY',
                windows=dict(zip(('1','5','10'),snap['main'][sym])))
            if archive and archive[0]==snap['day'] and sym in archive[1]:
                stock['capital']['main']['windows']['20']=archive[1][sym]
                stock['capital']['main']['window20_basis']='固定历史逐日加总，补充数据按百元取整'
        for metric in ('margin','south'):
            seq=cap[metric]['series'].get(sym)
            if not seq:continue
            stock['capital'][metric]=dict(day=cap[metric]['days'][-1],unit='HKD' if metric=='south' else 'CNY',
                windows={str(n):round(sum(x[0] for x in seq[-n:]),2) for n in (1,5,10,20,60)
                         if len(seq)>=n and all(seq[-n:])})
        if sym in cap['active']:stock['southbound_top10']=cap['active'][sym][:10]


def values(cap, metric, window):
    if metric not in LABELS:
        raise ValueError('口径限 main、margin 或 south')
    if metric == 'main':
        if window not in (1,5,10):
            raise ValueError('主力快照支持 1、5、10 日')
        return cap['main']['day'], {s:v[(1,5,10).index(window)] for s,v in cap['main']['main'].items()}
    if window not in (1,5,10,20,60):
        raise ValueError('窗口限 1、5、10、20、60 日')
    group = cap[metric]
    return group['days'][-1], {s:round(sum(v[0] for v in row[-window:]),2)
            for s,row in group['series'].items() if len(row)>=window and all(row[-window:])}


def groups_for(stocks, graph, day):
    groups = defaultdict(list)
    for s in stocks:
        if s['industry']!='未分类':
            key=('HK:' if s['symbol'].endswith('.HK') else 'A:')+s['industry']
            groups[key].append(s['symbol'])
    for symbol,categories in graph.categories_at(day).items():
        for c in categories:
            groups['biz:'+c].append(symbol)
    return groups


def timing(dataset, members):
    # Fix each day's universe before looking at subsequent prices.
    days, series = dataset['days'], dataset['series']
    pool = [series[s] for s in members if s in series]
    rows = []
    if len(pool)<3:
        return None
    for i,d in enumerate(days):
        known = [r for r in pool if r[i] and r[i][1] is not None]
        if len(known)<3:
            continue
        def future(n):
            if i+n>=len(days):return None
            changes=[]
            for r in known:
                path=r[i+1:i+n+1]
                if any(not v or v[1] is None for v in path):return None
                changes.append((prod(1+v[1]/100 for v in path)-1)*100)
            return round(mean(changes),4)
        rows.append(dict(day=d,count=len(known),flow=round(sum(r[i][0] for r in known),2),
                         same=round(mean(r[i][1] for r in known),4),next=future(1),five=future(5)))
    if not rows:return None
    return dict(rows=rows,stats={k:summarize(rows,k) for k in ('same','next','five')})


BASIS = ('按快照行业或财报分组回看，存在事后选样。每期至少 3 只有资金和涨跌记录的成分，'
         '固定当期成分计算后续等权表现，未来缺值整期留空。港股按持仓披露日序列，'
         '非连续交易时段可能省略。五期窗口重叠，相关不代表可交易收益。')


def panel(data, ceiling, stocks, graph):
    capital = load_capital(data,ceiling)
    groups=groups_for(stocks,graph,capital['as_of'])
    for metric in ('margin','south'):
        block=capital[metric]
        block['timing']={key:study for key,members in groups.items()
                         if (study:=timing(block,members))}
    capital['basis']=BASIS
    return capital


def rotation_report(data, ceiling, metric, category, window, limit):
    from market_catalog import directory, expanded_graph
    if not 1<=limit<=100:
        raise ValueError('limit 限 1 到 100')
    cap=load_capital(data,ceiling)
    historic = metric=='main' and window==20
    day, by_stock=archived_main(data,ceiling) if historic else values(cap,metric,window)
    graph=expanded_graph(data)
    groups=groups_for(directory(data,ceiling)['stocks'],graph,day)
    rows=[]
    for key,members in groups.items():
        label=graph.categories[key[4:]]['label'] if key.startswith('biz:') else key.split(':',1)[1]
        if category and category not in (key,key.split(':',1)[1],label):continue
        matched={s:by_stock[s] for s in members if s in by_stock}
        if not matched:continue
        row=dict(id=key,label=label,covered=len(matched),members=len(members),
                 net=round(sum(matched.values()),2),positive=sum(v>0 for v in matched.values()))
        if metric!='main' and 2*window<=len(cap[metric]['days']):
            paths=[cap[metric]['series'][s][-2*window:] for s in matched]
            fixed=[r for r in paths if all(r)]
            if len(fixed)>=3:
                prior=sum(v[0] for r in fixed for v in r[:window])
                current=sum(v[0] for r in fixed for v in r[window:])
                row['comparison']=dict(count=len(fixed),prior=round(prior,2),
                                       current=round(current,2),delta=round(current-prior,2))
        if category:
            row.update(by_symbol=matched,missing=sorted(set(members)-matched.keys()))
            if metric!='main':
                row['timing']=timing(cap[metric],members)
        rows.append(row)
    rows.sort(key=lambda r:-r['net'])
    note = ('固定历史20日逐日净额，人民币元。东方财富原值及准上市转引的东财口径百元值。'
            if historic else NOTES[metric]+BASIS)
    return dict(day=day,metric=LABELS[metric],window=window,total=len(rows),sectors=rows[:limit],
                source=LINKS[metric],note=note+'板块可能重叠，勿跨组累加。')
