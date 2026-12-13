import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import create_app
from sector_network import sector_network
from rotation import Rotation
from market_catalog import explorer, search_market, links
from market_quotes import parse_ifind, parse_tencent, latest_quote

DATA = Path(__file__).resolve().parents[1]/"data"
DAY = "2026-12-11"


class MarketTests(unittest.TestCase):
    def test_compact_http_payload_and_deferred_funding(self):
        with patch.dict(os.environ, {"FINGRAPH_AS_OF": DAY, "FINGRAPH_OFFLINE": "1"}):
            client = TestClient(create_app())
            default = client.get("/api/market-explorer")
            compact = client.get("/api/market-explorer?compact=true")
            detail = client.get("/api/market-capital")
            for response in (default, compact, detail):
                self.assertEqual(response.status_code, 200, response.text[:500])
            full, slim, histories = default.json(), compact.json(), detail.json()
            self.assertLess(len(compact.content), len(default.content) * 0.7)
            self.assertEqual(slim["stocks"], full["stocks"])
            self.assertEqual(slim["graph"], full["graph"])
            for k in ("margin", "south"):
                block = slim["capital"][k]
                self.assertNotIn("series", block)
                self.assertNotIn("timing", block)
                self.assertEqual(histories[k], full["capital"][k])
                self.assertEqual(block["days"], histories[k]["days"])

    def test_directory_and_graph(self):
        raw = explorer(DATA,DAY)
        ids = {s["symbol"] for s in raw["stocks"]}
        self.assertEqual(len(ids),len(raw["stocks"]))
        self.assertTrue({"000001.SZ","600519.SH","920001.BJ","00700.HK"} <= ids)
        graph = raw["graph"]
        nodes = {n["id"] for n in graph["nodes"]}
        sources = {s["id"] for s in graph["sources"]}
        self.assertEqual(len(graph["nodes"]),len(nodes))
        for edge in graph["edges"]:
            self.assertTrue({edge["source"],edge["target"]} <= nodes)
            self.assertTrue(set(edge["source_ids"]) <= sources)
        for target, count in (("ups",4),("optical-chip",8)):
            self.assertEqual(sum(e["target"]==target for e in graph["edges"] if e["type"]=="DISCLOSES_BUSINESS"),count)

    def test_overlap_edges_and_flows(self):
        graph = explorer(DATA,DAY)["graph"]
        overlap = [e for e in graph["edges"] if e["type"] == "SHARES_ISSUERS"]
        self.assertEqual(len({tuple(sorted([e["source"], e["target"]])) for e in overlap}), 30)
        for e in overlap:
            self.assertFalse(e["directed"])
            for symbol in e["symbols"]:
                self.assertEqual(set(e["citations"][symbol]), {e["source"], e["target"]})
        for n in graph["nodes"]:
            if n["type"] != "SectorFlow":
                continue
            f = n["properties"]
            if f["daily_cny"] is not None:
                self.assertEqual(f["window"],len(f["daily_cny"]))
                self.assertAlmostEqual(f["net_cny"]+f["rounding_cny"],sum(f["daily_cny"]),delta=.01)
                self.assertLessEqual(abs(f["rounding_cny"]),10000*f["covered"]*f["window"])
            self.assertEqual(f["members"],len(f["missing"])+f["covered"])
            self.assertAlmostEqual(f["net_cny"],sum(f["by_symbol_cny"].values()),delta=0.01)

    def test_cutoff_partial_and_missing_flows(self):
        view = Rotation(DATA,DAY)
        result = sector_network(view,"ups",20)
        self.assertEqual(result["flow"]["covered"],4)
        self.assertEqual(result["flow"]["missing"],[])
        self.assertEqual(len(result["flow"]["daily_cny"]),20)
        partial = sector_network(Rotation(DATA,DAY,"2026-12-10"),"ups",20)["flow"]
        self.assertEqual(partial["covered"],2)
        self.assertEqual(set(partial["missing"]),{"002518.SZ","300376.SZ"})
        self.assertEqual(sector_network(view,"ups",5)["flow"]["covered"],4)
        self.assertFalse(sector_network(view,"data-center",5)["flow"]["missing"])
        old = Rotation(DATA,DAY,"2026-08-31")
        self.assertIsNone(sector_network(old,"server",5)["flow"])
        with self.assertRaises(ValueError):
            sector_network(view,"ups",2)

    def test_prices(self):
        raw=explorer(DATA, DAY)
        checks=[r for r in raw["stocks"] if "check" in r]
        self.assertEqual(len(checks),102)
        for r in checks:
            for key in ("day_pct","close"):
                self.assertEqual(r[key],r["check"][key])
        self.assertEqual(links("00700.HK")["行情与资金"],"https://stockpage.10jqka.com.cn/HK0700/")
        self.assertIn("HK80011",links("80011.HK")["行情与资金"])

    def test_cutoff_and_offline(self):
        with self.assertRaises(ValueError):
            search_market(DATA,"2026-12-10","00700")
        with patch.dict(os.environ,{"FINGRAPH_OFFLINE":"1"}):
            with self.assertRaises(ValueError):
                latest_quote(DATA,"2099-01-01","00700.HK")

    def test_providers(self):
        row={"thscode":"000001.SZ","table":{"latest":[12.1]},"time":["2026-12-11 15:00:00"]}
        raw={"errorcode":0,"tables":[row]}
        self.assertEqual(parse_ifind(raw,"000001.SZ")["price"],12.1)
        with self.assertRaises(ValueError):
            parse_ifind(raw,"600519.SH")
        fields=['']*42
        fields[0]='v_hk00700="100'
        fields[2],fields[3],fields[30],fields[32]="00700","347.2","2026/12/11 16:08:42","-0.63"
        self.assertEqual(parse_tencent("~".join(fields).encode(),"00700.HK")["price"],347.2)
        fields[40]="S"
        with self.assertRaises(ValueError):
            parse_tencent("~".join(fields).encode(),"00700.HK")

    def test_web(self):
        client=TestClient(create_app(DATA,persist=False))
        self.assertIn('/watchlist',client.get('/').text)
        self.assertEqual(client.get('/watchlist').status_code,200)
        with patch.dict(os.environ,{"FINGRAPH_AS_OF":DAY}):
            self.assertEqual(client.get('/api/market-explorer').json()['as_of'],DAY)
        self.assertEqual(client.post('/api/market-quote?symbol=00700.HK').status_code,403)

    def test_expanded_history(self):
        from market_graph import market_graph
        from industry_study import rotation_study
        from capital import rotation_report
        view=Rotation(DATA,DAY)
        prices=view.expanded_prices()
        self.assertEqual(len(prices),102)
        self.assertEqual(len(view.price),41)
        self.assertEqual(sum(len(prices[s]) for s in prices.keys()-view.price.keys()),28691)
        raw=explorer(DATA,DAY)
        self.assertEqual(sum(s['industry']=='未分类' for s in raw['stocks']),0)
        hits=search_market(DATA,DAY,symbols=['688613.SH','920085.BJ','002518.SZ'])
        self.assertEqual({s['industry'] for s in hits['stocks'] if 'industry_source' in s},{'医疗器械','自动化设备'})
        extra=next(s for s in hits['stocks'] if s['symbol']=='002518.SZ')
        archive=rotation_report(DATA,DAY,'main','biz:ups',20,1)
        self.assertEqual(extra['capital']['main']['windows']['20'],archive['sectors'][0]['by_symbol']['002518.SZ'])
        for window in (1,5,10,20):
            totals=[n['properties'] for n in raw['graph']['nodes'] if n['type']=='SectorFlow' and n['properties']['window']==window]
            self.assertEqual(len(totals),28)
            self.assertTrue(all(r['members']==r['covered'] and len(r['daily_cny'])==window for r in totals))
        mid=Rotation(DATA,DAY,'2026-09-21')
        self.assertLessEqual(max(mid.expanded_prices()['002518.SZ']),'2026-09-21')
        g=market_graph(mid,'ups')
        self.assertFalse(any(k=='return20' for _,k in g['missing']))
        self.assertTrue(any(k=='flow5' for _,k in g['missing']))
        early=Rotation(DATA,DAY,'2026-12-01')
        ups=next(x for x in rotation_study(early,'expanded')['sectors'] if x['id']=='ups')
        self.assertEqual(ups['rows'][-1]['day'],'2026-12-01')
        self.assertIsNone(ups['rows'][-1]['next'])
        self.assertEqual(len(rotation_study(view)['sectors']),11)
        with self.assertRaises(ValueError):
            rotation_study(view,'invalid')

    def test_suspensions_are_explained_not_filled(self):
        current=Rotation(DATA,DAY).replay(2025)
        self.assertIsNone(current['net_pct']['equal'])
        self.assertEqual(len(current['missing_quotes']['equal']),7)
        gaps=current['quote_gaps']
        self.assertEqual(len(gaps),10)
        self.assertEqual(len({r['symbol'] for r in gaps}),6)
        for r in gaps:
            self.assertEqual(r['reason'],'停牌')
            self.assertLessEqual(r['evidence']['start'],r['day'])
            self.assertLess(r['day'],r['evidence']['resumed'])
        earlier=Rotation(DATA,DAY,'2025-12-31').replay(2025)
        self.assertTrue(any(r['symbol']=='002049.SZ' and 'evidence' not in r for r in earlier['quote_gaps']))

    def test_supplement_matches_provider_windows(self):
        snap=json.loads((DATA/'capital_snapshot.json').read_bytes())
        rows=json.loads((DATA/'main_supplement.json').read_bytes())
        self.assertEqual(len(rows),61)
        calendar=Rotation(DATA,DAY).days[-20:]
        for s,item in rows.items():
            dates=sorted(item['net'])
            self.assertEqual(dates[-1],snap['day'])
            self.assertEqual(dates[-20:],calendar)
            for n,value in zip((1,5,10),snap['main'][s]):
                delta=sum(item['net'][d] for d in dates[-n:])-value
                self.assertLessEqual(abs(delta),50*n)
