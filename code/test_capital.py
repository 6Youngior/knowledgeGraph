from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from capital import load_capital, rotation_report, values, timing
from refresh_capital import advance, records, due, CN, atomic, refresh, orders

DATA=Path(__file__).resolve().parents[1]/'data'
DAY='2026-12-11'


class CapitalTest(TestCase):
    def test_consistent_totals(self):
        cap=load_capital(DATA,DAY)
        self.assertEqual(len(cap['main']['main']),99)
        self.assertGreater(len(cap['main']['momentum']),8200)
        for metric,count in [('margin',3800),('south',650)]:
            dates=cap[metric]['days']
            self.assertEqual(dates,sorted(set(dates)))
            self.assertEqual(len(dates),60)
            self.assertGreater(len(values(cap,metric,5)[1]),count)
            self.assertTrue(all(len(row)==60 for row in cap[metric]['series'].values()))
        self.assertNotIn('00700.HK',values(cap,'margin',1)[1])
        self.assertLess(values(cap,'margin',1)[0],DAY)
        self.assertNotIn('002335.SZ',values(cap,'south',5)[1])
        self.assertEqual(values(cap,'south',1)[1]['00700.HK'],round(-330610*347.2,2))
        for metric in ('main','margin'):
            r=rotation_report(DATA,DAY,metric,'biz:ups',5,5)['sectors'][0]
            self.assertAlmostEqual(r['net'],sum(r['by_symbol'].values()))
            self.assertEqual(r['covered'],4 if metric=='main' else 3)

    def test_prior_coverage_and_missing_values(self):
        samples={'days':list(range(6)),'series':{s:[[5,1] for _ in range(6)] for s in 'ABC'}}
        samples['series']['A'][4]=None
        r=timing(samples,'ABC')['rows']
        self.assertIsNone(r[0]['five'])
        self.assertIsNone(r[3]['next'])
        self.assertIsNone(r[-1]['next'])
        self.assertEqual(len(r),5)

    def test_incomplete_market_or_duplicate(self):
        b={'days':['2026-12-10'],'series':{'1.SH':[[1,2]],'2.SZ':[[0,3]]}}
        rows={'2026-12-11':{'1.SH':[2,3]}}
        self.assertEqual(advance(b,rows,'margin'),(b,['2026-12-11']))
        rows['2026-12-11']['2.SZ']=[0,0]
        new,skipped=advance(b,rows,'margin')
        self.assertFalse(skipped)
        self.assertEqual(advance(new,rows,'margin')[0],new)
        self.assertEqual(len(new['days']),2)
        self.assertEqual(len(b['days']),1)
        v=dict(DATE=DAY,SCODE='1',RZJME=4,RZCHE=3,RZMRE=7,ZDF=1)
        with self.assertRaises(ValueError):records('margin',[v,v],{'1':'1.SH'})
        with self.assertRaises(ValueError):records('margin',[dict(v,RZJME=3)],{'1':'1.SH'})

    def test_intraday_quote_not_promoted(self):
        stamp=datetime(2026,12,14,14,59,tzinfo=CN)
        v=dict(f12='002335',f124=stamp.timestamp(),f62=1,f164=2,f174=3)
        with patch('refresh_capital.download',return_value=json.dumps(dict(data=dict(diff=[v])))):
            with self.assertRaises(ValueError):orders(dict(day=DAY,main={'002335.SZ':[1,2,3]}),stamp.date())

    def test_market_rollover(self):
        symbols={'000001':'000001.SZ','600001':'600001.SH'}
        rows=[dict(DATE='2026-12-14',SCODE=c,RZJME=4,RZCHE=3,RZMRE=7,ZDF=1) for c in symbols]
        days=load_capital(DATA,DAY)['margin']['days']
        block={'days':days,'series':{s:[[0,0]]*60 for s in symbols.values()}}
        new,skipped=advance(block,records('margin',rows,symbols),'margin')
        self.assertFalse(skipped)
        self.assertEqual(new['days'],days[1:]+['2026-12-14'])
        self.assertEqual(new['series']['000001.SZ'][-1],[4,1])

    def test_independent_safe_updates(self):
        now=datetime(2026,12,14,18,31,tzinfo=CN)
        self.assertTrue(due(now,'2026-12-14T09:00:00+08:00'))
        self.assertFalse(due(now,'2026-12-14T18:30:01+08:00'))
        with TemporaryDirectory() as tmp, patch.dict('os.environ',{'FINGRAPH_OFFLINE':'0','FINGRAPH_AS_OF':''}):
            d=Path(tmp)
            for name in ('market_directory.json','capital_history.json','capital_snapshot.json'):
                (d/name).write_bytes((DATA/name).read_bytes())
            with patch('refresh_capital.orders',side_effect=ValueError),patch('refresh_capital.report',return_value=[]):
                status=refresh(d,now,('margin','main'))
                self.assertIn('保留',status['sources']['main'])
                self.assertFalse((d/'daily/capital_snapshot.json').exists())
                self.assertEqual(status['sources']['margin'],'2026-12-10')
            layer=load_capital(d,DAY)
            atomic(d/'daily/capital_snapshot.json',dict(layer['main'],price_day='2026-12-14'))
            self.assertEqual(load_capital(d,DAY)['main']['price_day'],DAY)
            self.assertIsNone(load_capital(d,DAY)['last'])
            self.assertEqual(load_capital(d,'2026-12-14')['main']['price_day'],'2026-12-14')
