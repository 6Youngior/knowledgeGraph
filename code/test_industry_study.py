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

    def test_all_paths_have_valid_evidence(self):
        g=market_graph(Rotation(DATA,DAY))
        self.assertEqual(len(g['edges']),len({e['id'] for e in g['edges']}))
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
