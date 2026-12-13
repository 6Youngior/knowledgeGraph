"""Daily close overlay. No mutation of the frozen graph, forecast or replay files."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, time
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

CN = ZoneInfo("Asia/Shanghai")
DATA = Path(__file__).resolve().parents[1] / "data"
BASE = 'https://datacenter-web.eastmoney.com/api/data/v1/get?'
REPORTS = {
    'margin': ('RPTA_WEB_RZRQ_GGMX', 'DATE,SCODE,RZJME,RZCHE,RZMRE,ZDF', 'DATE,SCODE'),
    'south': ('RPT_MUTUAL_STOCK_HOLDRANKS', 'TRADE_DATE,SECUCODE,ADD_SHARES_REPAIR,CHANGE_RATE,CLOSE_PRICE', 'TRADE_DATE,SECUCODE'),
    'active': ('RPT_MUTUAL_TOP10DEAL', 'TRADE_DATE,MUTUAL_TYPE,DERIVE_SECURITY_CODE,BUY_AMT,SELL_AMT,NET_BUY_AMT,RANK', 'TRADE_DATE,MUTUAL_TYPE,RANK')
}


def atomic(path, doc):
    body=json.dumps(doc,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n'
    if path.exists() and path.read_text('utf8')==body:
        return
    with NamedTemporaryFile('w',dir=path.parent,encoding='utf8',delete=False) as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)


def download(url):
    sleep(.6)
    return subprocess.check_output(['curl','-fsS','--max-time','25','-e','https://quote.eastmoney.com/',url])


def report(metric, start, end):
    name,cols,order=REPORTS[metric]
    field=order.split(',')[0]
    cond=f"({field}>='{start}')({field}<='{end}')"
    if metric=='south':
        cond+='(RN=1)'
    page=1
    while True:
        params=dict(reportName=name,columns=cols,filter=cond,sortColumns=order,
                    sortTypes=','.join(['-1']*len(order.split(','))),pageNumber=page,pageSize=500)
        raw=json.loads(download(BASE+urlencode(params,safe=',')))
        if raw.get('code')==9201 and page==1:
            return
        body=raw['result']
        if not body or body['pages']>100:
            raise ValueError('来源未返回完整分页')
        if page==1:
            pages=body['pages']
        if body['pages']!=pages or not body['data']:
            raise ValueError('分页在下载时发生变化')
        yield from body['data']
        if page==pages:break
        page+=1


def records(metric, raw, symbols):
    result=defaultdict(dict)
    for r in raw:
        if metric=='margin':
            d,s=r['DATE'][:10],symbols.get(r['SCODE'])
            if not s or r['RZJME'] is None:continue
            net,change=r['RZJME'],r['ZDF']
            if net!=r['RZMRE']-r['RZCHE']:raise ValueError('融资净额校验失败')
        else:
            s,d=r['SECUCODE'],r['TRADE_DATE'][:10]
            if symbols.get(s[:5])!=s or not r['CLOSE_PRICE'] or r['ADD_SHARES_REPAIR'] is None:continue
            net,change=round(r['ADD_SHARES_REPAIR']*r['CLOSE_PRICE'],2),r['CHANGE_RATE']
        if s in result[d] or not math.isfinite(net) or (change is not None and not math.isfinite(change)):
            raise ValueError('重复记录或非有限值')
        result[d][s]=[net,change]
    return result


def advance(block, incoming, metric):
    """Append only comparable sessions. Keep partial venues out of joint totals."""
    days=list(block['days'])
    series={s:list(row) for s,row in block['series'].items()}
    old=Counter(s[-2:] for s,row in series.items() if row[-1])
    skipped=[]
    for day,rows in sorted(incoming.items()):
        if day<=days[-1]:continue
        counts=Counter(s[-2:] for s in rows)
        if any(counts[k]<.95*n for k,n in old.items()):
            skipped.append(day)
            break
        for s in set(series)|rows.keys():
            series.setdefault(s,[None]*len(days)).append(rows.get(s))
        days.append(day)
        old=counts
    return dict(days=days[-60:],series={s:r[-60:] for s,r in sorted(series.items()) if any(r[-60:])}),skipped


def next_days(last, end):
    start=datetime.fromisoformat(last).date()+timedelta(days=1)
    while start<=end:
        until=min(start+timedelta(days=7),end)
        yield start.isoformat(),until.isoformat()
        start=until+timedelta(days=1)


def orders(snap, today):
    ids=sorted(snap['main'])
    by_date=defaultdict(dict)
    for i in range(0,len(ids),100):
        batch=ids[i:i+100]
        secids=','.join(('1.' if s.endswith('.SH') else '0.')+s[:6] for s in batch)
        url='https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&fields=f12,f14,f2,f3,f62,f164,f174,f124&secids='+secids
        names={s[:6]:s for s in batch}
        for v in json.loads(download(url))['data']['diff']:
            sym=names[v['f12']]
            stamp=datetime.fromtimestamp(v['f124'],CN)
            day=stamp.date().isoformat()
            amounts=[v['f62'],v['f164'],v['f174']]
            if stamp.date()>today or stamp.time()<time(15) or not all(isinstance(x,(float,int)) and math.isfinite(x) for x in amounts):continue
            if sym in by_date[day]:raise ValueError('重复主力记录')
            by_date[day][sym]=amounts
    if not by_date:raise ValueError('无有效收盘资金')
    day=max(by_date)
    if day<snap['day'] or len(by_date[day])!=len(ids):
        raise ValueError('主力快照未齐，沿用前值')
    return dict(snap,day=day,main=by_date[day])


def quotes(snap, stocks, today):
    """Keep A and HK close dates independent. Never blend intraday records."""
    quotes=dict(snap.get('quotes',{}))
    dates=dict(snap.get('dates',{'A':snap['price_day'],'HK':snap['price_day']}))
    momentum=dict(snap['momentum'])
    for market in ('A','HK'):
        hk=market=='HK'
        ids={s['symbol'].split('.')[0]:s['symbol'] for s in stocks if s['symbol'].endswith('.HK')==hk}
        names=[v[-2:].lower()+c for c,v in ids.items()]
        by_day=defaultdict(dict)
        for i in range(0,len(names),100):
            text=download('https://qt.gtimg.cn/q='+','.join(names[i:i+100])).decode('gb18030',errors='replace')
            for line in text.splitlines():
                v=line.split('~')
                if len(v)<72 or v[2] not in ids or v[40] not in ('','S'):continue
                s=ids[v[2]]
                stamp=datetime.strptime(v[30],'%Y/%m/%d %H:%M:%S' if hk else '%Y%m%d%H%M%S')
                if stamp.date()>today or (v[40]!='S' and stamp.time()<time(16 if hk else 15)):continue
                indices=[32,62,66,67,68] if hk else [32,63,69,70,71]
                vals=None if v[40]=='S' or any(not v[k] for k in indices) else [float(v[k]) for k in indices]
                by_day[stamp.date().isoformat()][s]=[float(v[3]),None if v[40]=='S' else float(v[32]),vals]
        latest=max(by_day)
        if latest<=dates[market]:continue
        if len(by_day[latest])<len(ids)*.98:raise ValueError('收盘行情覆盖不足')
        dates[market]=latest
        for s in ids.values():
            momentum.pop(s,None)
            quotes.pop(s,None)
        for s,(close,pct,vals) in by_day[latest].items():
            if close<=0:continue
            quotes[s]=[close,pct]
            if vals:momentum[s]=vals
    return dict(snap,dates=dates,quotes=quotes,price_day=max(dates.values()))


def refresh(data=DATA, now=None, sources=('margin','south','active','main','prices')):
    if os.getenv('FINGRAPH_OFFLINE')=='1' or os.getenv('FINGRAPH_AS_OF'):
        raise ValueError('离线或固定日期模式禁止更新')
    now=now or datetime.now(CN)
    today=now.date() if now.time()>=time(17) else now.date()-timedelta(days=1)
    out=data/'daily'
    out.mkdir(exist_ok=True)
    def read(name):
        p=out/name
        return json.loads((p if p.is_file() else data/name).read_bytes())
    stocks=read('market_directory.json')['stocks']
    hist=read('capital_history.json')
    snap=read('capital_snapshot.json')
    status={'checked':now.isoformat(timespec='seconds'),'sources':{}}
    for metric in sources:
        try:
            if metric in ('main','prices'):
                new=orders(snap,today) if metric=='main' else quotes(snap,stocks,today)
                if metric=='main':
                    archive=out/'orders'
                    archive.mkdir(exist_ok=True)
                    atomic(archive/(new['day']+'.json'),new['main'])
                atomic(out/'capital_snapshot.json',new)
                snap=new
                msg=new['day' if metric=='main' else 'price_day']
            elif metric=='active':
                active={s:list(rows) for s,rows in hist['active'].items()}
                start=max(v[0] for rows in active.values() for v in rows)
                for a,b in next_days(start,today):
                    batch=defaultdict(dict)
                    for r in report(metric,a,b):
                        s=r['DERIVE_SECURITY_CODE']
                        if r['MUTUAL_TYPE'] not in ('002','004') or not s or not s.endswith('.HK'):continue
                        if abs(r['BUY_AMT']-r['SELL_AMT']-r['NET_BUY_AMT'])>.05:raise ValueError('上榜金额不符')
                        batch[r['TRADE_DATE'][:10]][(r['MUTUAL_TYPE'],r['RANK'])]=(s,r['NET_BUY_AMT'])
                    for d,group in sorted(batch.items()):
                        if len(group)!=20:raise ValueError('活跃榜不完整')
                        for (ch,rank),(s,net) in group.items():
                            active.setdefault(s,[]).insert(0,[d,ch,rank,net])
                        start=d
                hist=dict(hist,active=active,as_of=max(hist['as_of'],start))
                atomic(out/'capital_history.json',hist)
                msg=start
            else:
                symbols={s['symbol'].split('.')[0]:s['symbol'] for s in stocks
                         if (s['currency']=='HKD' if metric=='south' else not s['symbol'].endswith('.HK'))}
                block=hist[metric]
                msg=block['days'][-1]
                partial=[]
                for a,b in next_days(msg,today):
                    incoming=records(metric,report(metric,a,b),symbols)
                    block,partial=advance(block,incoming,metric)
                    msg=block['days'][-1]
                    if partial:break
                hist=dict(hist,**{metric:block},as_of=max(hist['as_of'],msg))
                if metric=='margin' and msg>=hist.get('partial_day','2026-12-11'):hist['partial']={}
                atomic(out/'capital_history.json',hist)
                if partial:msg+=' · 后续未齐'
            status['sources'][metric]=msg
        except Exception as exc:
            reason=('行情源未响应' if isinstance(exc, subprocess.SubprocessError) else '数据缺失或未通过校验')
            status['sources'][metric]='保留上次数据 · '+reason
    atomic(out/'status.json',status)
    return status


def due(now,last):
    local=now.astimezone(CN)
    slot='18:30' if local.time()>=time(18,30) else '08:45' if local.time()>=time(8,45) else None
    if not slot:return False
    return not last or last[:16]<local.date().isoformat()+'T'+slot


def start_watcher():
    mode=os.getenv('FINGRAPH_DAILY','0')
    if mode in ('1','cloud') and not os.getenv('FINGRAPH_AS_OF') and os.getenv('FINGRAPH_OFFLINE')!='1':
        from threading import Thread
        from cloud_capital import watch_cloud
        target=watch_cloud if mode=='cloud' else watch
        Thread(target=target,daemon=True,name='market-daily').start()
        return mode
    return False


def watch():
    status=DATA/'daily/status.json'
    while True:
        try:
            last=json.loads(status.read_bytes())['checked'] if status.exists() else None
            if due(datetime.now(CN),last):
                print(refresh(),flush=True)
        except Exception as exc:
            print('更新未完成',type(exc).__name__,flush=True)
        sleep(300)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--watch',action='store_true',help='在本机运行时按北京时间 08:45 和 18:30 检查')
    parser.add_argument('--only',choices=['margin','south','active','prices','main'])
    args=parser.parse_args()
    if args.watch and (os.getenv('FINGRAPH_OFFLINE')=='1' or os.getenv('FINGRAPH_AS_OF')):
        parser.error('离线或固定日期模式禁止更新')
    if args.watch:watch()
    elif args.only:print(refresh(sources=[args.only]))
    else:print(refresh())
