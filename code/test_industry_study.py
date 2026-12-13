import unittest
from pathlib import Path
from industry_study import company_paths, events, rotation_study
from market_catalog import expanded_graph
from market_graph import market_graph
from rotation import Rotation

DATA = Path(__file__).resolve().parents[1]/'data'
DAY = '2026-12-11'


class IndustryStudyTest(unittest.TestCase):
    def test_supply_direction(self):
        result=company_paths(Rotation(DATA,DAY),'国芯科技')
        self.assertIn(['688981.SH','688262.SH','600941.SH'],[p['symbols'] for p in result['paths']])
        for path in result['paths']:
            self.assertTrue(all(e['type']=='SUPPLIES' and e['url'] for e in path['evidence']))
        before=company_paths(Rotation(DATA,DAY,'2026-08-27'),'国芯科技')
        self.assertFalse(before['direct'])
        self.assertFalse(before['paths'])

    def test_extended_supply_and_named_organizations(self):
        view=Rotation(DATA,DAY)
        result=company_paths(view,'英威腾')
        supplier='org:苏州新联电机有限公司'
        customer='org:常州市步云工控自动化股份有限公司'
        self.assertIn(supplier,result['suppliers'])
        self.assertIn(customer,result['customers'])
        self.assertIn('301120.SZ',result['suppliers'])
        self.assertIn('002334.SZ',company_paths(view,supplier[4:])['customers'])
        self.assertIn('002334.SZ',company_paths(view,customer)['suppliers'])
        self.assertIn('002334.SZ',company_paths(view,'301120')['customers'])
        self.assertNotIn('600036.SH',result['customers'])
        self.assertTrue(any(r['type']=='BID_WON' and r['target']=='600036.SH' for r in result['direct']))
        self.assertTrue(all('600036.SH' not in p['symbols'] for p in result['paths']))
        self.assertTrue(any(p['symbols']==[supplier,'002334.SZ',customer] for p in result['paths']))

    def test_chain_window_and_absence(self):
        view=Rotation(DATA,DAY)
        recent=company_paths(view,'002334.SZ',since='2026-01-01')
        self.assertNotIn('301120.SZ',recent['suppliers'])
        self.assertTrue(all(e['day']>='2026-01-01' for p in recent['paths'] for e in p['evidence']))
        self.assertFalse(company_paths(view,'英威腾',depth=1)['paths'])
        self.assertFalse(company_paths(view,'英威腾',since='2026-12-01')['direct'])
        self.assertNotIn('org:苏州新联电机有限公司',
                         company_paths(Rotation(DATA,DAY,'2026-08-27'),'英威腾')['names'])
        with self.assertRaises(ValueError):
            company_paths(view,'英威腾',since='2026-12-12')
        self.assertFalse(company_paths(view,'000002.SZ')['direct'])

    def test_chain_integrity(self):
        from industry_study import chains
        rows=chains(Rotation(DATA,DAY))
        names={}
        for r in rows:
            self.assertIn(r['reporter'],(r['source'],r['target']))
            self.assertNotEqual(r['source'],r['target'])
            self.assertTrue(r['quote'] and r['title'] and r['url'].startswith('https://'))
            if 'pdf_sha256' in r:
                self.assertRegex(r['pdf_sha256'],r'^[a-f0-9]{64}$')
                self.assertTrue(r['url'].endswith('#page='+str(r['page'])))
            for k in ('source','target'):
                self.assertEqual(names.setdefault(r[k],r[k+'_name']),r[k+'_name'])
        self.assertFalse(set(expanded_graph(DATA).companies)-names.keys())
        self.assertGreaterEqual(len(names),5000)
        supply={r[k] for r in rows if r['type']=='SUPPLIES' for k in ('source','target')}
        self.assertFalse(set(expanded_graph(DATA).companies)-supply)
        for side in ('source','target'):
            self.assertFalse(set(expanded_graph(DATA).companies)-{r[side] for r in rows if r['type']=='SUPPLIES'})

    def test_chain_confidence_and_pagination(self):
        view=Rotation(DATA,DAY)
        full=company_paths(view,'002335.SZ',path_limit=500)
        self.assertEqual(full['coverage']['low_confidence'],4665)
        for path in full['paths']:
            low=any(e['confidence']=='low' for e in path['evidence'])
            self.assertEqual(path['confidence'],'low' if low else 'standard')
        ordinary=[p for p in full['paths'] if p['confidence']=='standard']
        self.assertEqual(len(full['paths'])-len(ordinary),5)
        page=company_paths(view,'002335.SZ',include_low_confidence=False,path_offset=250,path_limit=20)
        self.assertEqual(page['paths'],ordinary[250:])
        self.assertEqual(page['path_total'],len(ordinary))
        self.assertIsNone(page['next_path_offset'])
        self.assertEqual(page['coverage']['relations'],739)
        self.assertEqual(page['coverage']['low_confidence'],0)
        empty=company_paths(view,'600519.SH',include_low_confidence=False)
        for field in ('direct','suppliers','customers','paths'):
            self.assertEqual(empty[field],[])

    def test_related_table_exclusions(self):
        from chain_tables import extract_tables
        sample = """序号   供应商名称   采购额（元） 占采购额比例
1   第一名            125,100.00    14.01%
2   001-公司          115,300.00    13.50%
3   例子材料股份有限公司 101,000.00 12.10%
4   某光电有限公司    99,000.00 11.90%
合计
关联方  关联交易内容  本期发生额  上期发生额
示例信息技术有限公司    销售商品     600,101.00     510,000.00
其他客户有限公司        销售商品     700,000.00
示例采购服务有限公司    采购商品     0.00
上期采购服务有限公司    采购商品                                190,000.00
示例电子技术有限公司    采购商品      100,000.00   否
"""
        rows=list(extract_tables(sample))
        self.assertEqual([(x[1],x[2]) for x in rows],
                         [(True,'例子材料股份有限公司'),(False,'示例信息技术有限公司')])

    def test_chain_beyond_sample_and_paging(self):
        view=Rotation(DATA,DAY)
        hk=company_paths(view,'00763.HK')
        self.assertEqual(hk['symbol'],'000063.SZ')
        self.assertEqual(hk['matched_hk_listing'],'00763.HK')
        self.assertEqual(hk['direct'],company_paths(view,'000063.SZ')['direct'])
        first=company_paths(view,'000066',path_limit=3)
        second=company_paths(view,'000066',path_offset=first['next_path_offset'],path_limit=3)
        self.assertEqual(first['paths']+second['paths'],company_paths(view,'000066',path_limit=6)['paths'])
        self.assertGreater(first['path_total'],6)
        with self.assertRaises(ValueError):
            company_paths(view,'002334',path_limit=0)
        self.assertIn('688385.SH',company_paths(view,'920008')['suppliers'])
        self.assertIn('000595.SZ',company_paths(view,'科华数据')['customers'])
        self.assertIn('org:深圳市凯琦佳科技股份有限公司',company_paths(view,'英威腾')['suppliers'])
        self.assertGreaterEqual(len(company_paths(view,'贵州茅台')['customers']),1)

    def test_all_paths_have_valid_evidence(self):
        g=market_graph(Rotation(DATA,DAY))
        self.assertEqual(len(g['edges']),len({e['id'] for e in g['edges']}))
        chain=[e for e in g['edges'] if 'extraction' in e]
        self.assertEqual(len(chain),5404)
        self.assertEqual(sum(e['confidence']=='low' for e in chain),4665)
        for edge in chain:
            expected='low' if edge['extraction'] in ('rank','related') else 'standard'
            self.assertEqual(edge['confidence'],expected)
        refs = {s['id'] for s in g['sources']}
        nodes = {n['id'] for n in g['nodes']}
        for e in g['edges']:
            self.assertTrue({e['source'], e['target']} <= nodes)
            self.assertTrue(e['source_ids'] and set(e['source_ids']) <= refs)
            if e['type'] in ('SUPPLIES', 'COMPETES_WITH', 'QUALIFIED', 'ADOPTED_BY', 'PEER'):
                self.assertTrue(e['evidence'] and e['reporter'])
            if e['type']=='THEMATIC_EXPOSURE':
                self.assertTrue(all(r['day']<=e['available_at'] for r in e['reasons']))
            if e.get('move'):
                self.assertLess(e['available_at'],e['move']['start'])
                self.assertLess(e['move']['start'],e['move']['end'])

    def test_event_cutoff(self):
        g=expanded_graph(DATA)
        def green(day):
            return [r for r in events(Rotation(DATA,DAY,day),g) if r['id']=='policy:2026-09-21']
        self.assertFalse(green('2026-09-18'))
        self.assertTrue(all(r['move'] is None for r in green('2026-09-21')[0]['companies']))
        self.assertTrue(all(r['move']['end']=='2026-09-30' for r in green('2026-09-30')[0]['companies']))

    def test_no_future_returns(self):
        v=Rotation(DATA,DAY,'2026-11-13')
        for s in rotation_study(v)['sectors']:
            r=s['rows']
            self.assertTrue(all(x['day']<='2026-11-13' for x in r))
            self.assertIsNone(r[-1]['next'])
            self.assertTrue(all(x['five'] is None for x in r[-5:]))
            self.assertGreaterEqual(min(x['count'] for x in r),3)
