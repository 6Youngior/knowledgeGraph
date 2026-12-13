"""GitHub Actions publisher and read-only snapshot client (standard library only)."""
import argparse
from datetime import date, datetime, timedelta
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from time import sleep

from refresh_capital import CN, DATA, atomic, refresh

REPO = "6Youngior/knowledgeGraph"
BRANCH = "zhang-l-i-n-market-daily"
BASE = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
FILES = {"history":"capital_history.json", "snapshot":"capital_snapshot.json"}
SOURCES = ("main","prices","margin","south","active")


def load(path):
    return json.loads(path.read_bytes())


def times(doc):
    h,s=doc['history'],doc['snapshot']
    quotes=s.get('dates',{'A':s['price_day'],'HK':s['price_day']})
    return (h['margin']['days'][-1],h['south']['days'][-1],
            max(t[0] for rows in h['active'].values() for t in rows),
            s['day'],quotes['A'],quotes['HK'])


def baseline(data):
    return {key:load(data/name) for key,name in FILES.items()}


def check(doc, previous, today):
    """Reject inconsistent, future or regressing releases before any file replace."""
    if doc.get('version')!=1 or set(doc['status']['sources'])!=set(SOURCES):
        raise ValueError('不完整的日更状态')
    checked=datetime.fromisoformat(doc['status']['checked'])
    if checked.tzinfo is None or checked.astimezone(CN).date()>today:
        raise ValueError('检查时间异常')
    if 'status' in previous and checked<datetime.fromisoformat(previous['status']['checked']):
        raise ValueError('远端检查时间较早')
    dates=times(doc)
    if any(d<prior or date.fromisoformat(d)>today for d,prior in zip(dates,times(previous))):
        raise ValueError('快照倒退或包含未来交易日')
    hist,snap=doc['history'],doc['snapshot']
    if hist['as_of']!=max(dates[:3]) or snap['price_day']!=max(dates[-2:]):
        raise ValueError('汇总日与来源日期不符')
    for metric in ('margin','south'):
        block=hist[metric]
        days=block['days']
        if days!=sorted(set(days)) or len(days)!=60:
            raise ValueError('观察窗口不完整')
        if sum(bool(r[-1]) for r in block['series'].values()) < .95*sum(
                bool(r[-1]) for r in previous['history'][metric]['series'].values()):
            raise ValueError('资金覆盖下降超过 5%')
        for row in block['series'].values():
            if len(row)!=len(days) or any(v is not None and (len(v)!=2 or not math.isfinite(v[0])
                        or v[1] is not None and not math.isfinite(v[1])) for v in row):
                raise ValueError('证券日线结构异常')
    if set(snap['main'])!=set(previous['snapshot']['main']):
        raise ValueError('主力资金样本不一致')
    for key,width in (('main',3),('momentum',5)):
        if not snap[key] or any(len(r)!=width or not all(map(math.isfinite,r)) for r in snap[key].values()):
            raise ValueError('区间数据异常')
    if len(snap['momentum'])<.95*len(previous['snapshot']['momentum']):
        raise ValueError('行情覆盖不足')
    return doc


def publish(data, target, now=None):
    """Run on a clean runner. State checkout contains JSON only, never executed."""
    now=now or datetime.now(CN)
    base=baseline(data)
    path=target/'market.json'
    old=check(load(path),base,now.date()) if path.exists() else base
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp)
        shutil.copyfile(data/'market_directory.json',stage/'market_directory.json')
        for key,name in FILES.items():
            atomic(stage/name,old[key])
        status=refresh(stage,now)
        daily=stage/'daily'
        doc={'version':1,'status':status}
        for key,name in FILES.items():
            doc[key]=load(daily/name) if (daily/name).exists() else old[key]
        check(doc,old,now.date())
        errors=[k for k,v in status['sources'].items() if v.startswith('保留')]
        lines=['### 市场更新 '+status['checked'],'']
        for name,message in status['sources'].items():
            if name in errors or '未齐' in message:
                print('::warning::'+name+' '+message)
            lines.append('- '+name+' '+message)
        if os.getenv('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf8') as f:
                f.write('\n'.join(lines)+'\n')
        print('\n'.join(lines),flush=True)
        if len(errors)==len(SOURCES):
            raise RuntimeError('所有来源均未响应，保留仓库原版本')
        target.mkdir(exist_ok=True)
        for day in (daily/'orders').glob('*.json'):
            date.fromisoformat(day.stem)
            (target/'orders').mkdir(exist_ok=True)
            atomic(target/'orders'/day.name,load(day))
        atomic(path,doc)
        return doc


def sync(data=DATA, now=None):
    if os.getenv('FINGRAPH_OFFLINE')=='1' or os.getenv('FINGRAPH_AS_OF'):
        raise ValueError('历史模式或离线模式禁用同步')
    now=now or datetime.now(CN)
    out=data/'daily'
    out.mkdir(exist_ok=True)
    path=out/'github.json'
    raw=subprocess.check_output(['curl','-fsS','--max-time','60','--max-filesize','25000000',
                                 '--retry','2',BASE+'/market.json'])
    old=load(path) if path.exists() else baseline(data)
    doc=check(json.loads(raw),old,now.date())
    if not path.exists():
        for key,name in FILES.items():
            if (out/name).is_file():
                old[key]=load(out/name)
        check(doc,old,now.date())
    atomic(path,doc)
    return doc['status']


def watch_cloud(data=DATA):
    while True:
        try:
            status=sync(data)
            print('GitHub 市场快照',status['checked'],flush=True)
            delay=1800
        except Exception as exc:
            print('云端同步失败，保留现有版本',type(exc).__name__,flush=True)
            delay=600
        sleep(delay)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--publish',type=Path,help='Actions 数据分支检出目录')
    args=parser.parse_args()
    if args.publish:
        publish(DATA,args.publish)
    else:
        print(sync())
