"""Reproduce the 2026-12-11 close comparison from the archived THS endpoints.
Use --cache DIR for local v6 line responses named ths000001 and thsq000001.
The rolling endpoints eventually expire. Never silently substitute a different day.
"""
import argparse
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import json
import time
from urllib.request import urlopen

DATA = Path(__file__).resolve().parents[1] / 'data'
DAY = "20261211"
START = "20261113"


def line(code, adjusted, cache):
    url = f'https://d.10jqka.com.cn/v6/line/hs_{code}/0{int(adjusted)}/last.js'
    if cache:
        text = (cache / (('thsq' if adjusted else 'ths') + code)).read_text('utf8')
    else:
        time.sleep(.6)
        with urlopen(url, timeout=20) as response:
            text = response.read().decode('utf8')
    if not text.startswith(f'quotebridge_v6_line_hs_{code}_'):
        raise ValueError(code)
    raw = json.loads(text[text.index('{'):text.rindex('}')+1])
    bars = [row.split(',') for row in raw['data'].split(';') if row]
    return {r[0]: Decimal(r[4]) for r in bars if r[0] <= DAY}, url


def compare(cache=None):
    catalog = json.loads((DATA / 'market_directory.json').read_text('utf8'))
    stocks = {r['symbol']: r for r in catalog['stocks']}
    pool = {c['symbol'] for file in ('market_disclosures', 'final_graph/research_graph')
            for c in json.loads((DATA / (file+'.json')).read_text('utf8'))['companies']}
    rows = {}
    for symbol in sorted(pool | {'600519.SH','000001.SZ','920001.BJ'}):
        code = symbol[:6]
        bars, url = line(code, False, cache)
        change = ((bars[DAY]/bars['20261210']-1)*100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        stock = stocks[symbol]
        check = dict(url=url, close=float(bars[DAY]), day_pct=float(change),
                     close_match=stock['close']==float(bars[DAY]), pct_match=stock['day_pct']==float(change))
        if symbol in pool:
            adj, source = line(code, True, cache)
            if START in adj and DAY in adj and adj[DAY] == bars[DAY]:
                check.update(qfq_url=source, start_qfq=float(adj[START]),
                             return_pct=round(float((adj[DAY]/adj[START]-1)*100),6))
        rows[symbol] = check
    return dict(as_of='2026-12-11', start='2026-11-13', rows=rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    result=compare(args.cache)
    if args.write:
        (DATA/'market_check.json').write_text(json.dumps(result,indent=2)+'\n','utf8')
    rows=result['rows']
    print(len(rows),sum(r['close_match'] for r in rows.values()),sum(r['pct_match'] for r in rows.values()),
          sum('return_pct' in r for r in rows.values()))
