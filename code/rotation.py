"""Filing-based A-share rotation and matched HK listings, retrospective only."""
from datetime import date
import json
from pathlib import Path
from statistics import mean
from final_graph import GraphHistory


# Evidence availability, not first trading day. The undated Sina URL is
# conservatively tied to the date of the archived market snapshot.
CROSS_LISTING_EVIDENCE = {
    "688981.SH": ("2026-12-11", "https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12743750&stockid=688981"),
    "688347.SH": ("2026-06-05", "https://static.cninfo.com.cn/finalpage/2026-06-04/1225350027.PDF"),
    "688385.SH": ("2024-09-11", "https://www.sse.com.cn/disclosure/listedinfo/announcement/c/new/2024-09-10/688385_20240910_PPAT.pdf"),
}


class Rotation:
    def __init__(self, data, ceiling, as_of="latest"):
        end = date.fromisoformat(str(ceiling))
        requested = end if as_of == "latest" else date.fromisoformat(as_of)
        if requested > end:
            raise ValueError("超出服务日期上限")
        raw = json.loads((data / "rotation.json").read_text("utf8"))
        self.data = data
        self.graph = GraphHistory.for_peer_research(data)
        self.pairs = {a: h for a, h in raw["pairs"].items()
                      if a in CROSS_LISTING_EVIDENCE
                      and CROSS_LISTING_EVIDENCE[a][0] <= requested.isoformat()}
        self.price = {s: {d: p for d, p in v["closes"] if d <= requested.isoformat()}
                      for s, v in raw["series"].items()}
        self.days = sorted(set().union(*(self.price[s] for s in self.graph.companies)))
        if len(self.days) < 21:
            raise ValueError("不足 21 个交易日")
        self.meta = dict(price_as_of=self.days[-1], snapshot=raw["snapshot"],
                         scope="38只AI样本，腾讯历史快照回放，非当时留存或实盘")

    def expanded_prices(self):
        """For market research only. The frozen replay universe stays unchanged."""
        extra = json.loads((self.data / "market_prices_history.json").read_bytes())["series"]
        cutoff = self.days[-1]
        return {**self.price, **{s: {day: price for day, price in row["closes"] if day <= cutoff}
                                 for s, row in extra.items()}}

    def change(self, s, start, end):
        return self.price[s][end] / self.price[s][start] - 1

    def rank(self, i):
        day, start = self.days[i], self.days[i-20]
        groups, returns = {}, {}
        for s, cats in self.graph.categories_at(day).items():
            if day not in self.price[s] or start not in self.price[s]:
                continue
            returns[s] = self.change(s, start, day)
            for c in cats:
                groups.setdefault(c, []).append(s)
        rows = [dict(category=c, label=self.graph.categories[c]["label"], symbols=sorted(ss),
                     return_pct=100 * mean(returns[s] for s in ss),
                     advancing=sum(returns[s] > 0 for s in ss))
                for c, ss in groups.items() if len(ss) >= 3]
        return sorted(rows, key=lambda r: (-r["return_pct"], r["category"])), returns

    def sectors(self, category=""):
        rows, returns = self.rank(len(self.days)-1)
        previous = {}
        if len(self.days) >= 26:
            previous = {r["category"]: n for n, r in enumerate(self.rank(len(self.days)-6)[0], 1)}
        for n, r in enumerate(rows, 1):
            r.update(rank=n, prior_rank_5d=previous.get(r["category"]))
        chosen = next((r for r in rows if category in (r["category"], r["label"])), None) if category else next(iter(rows), None)
        if not chosen:
            raise ValueError("该日无满足至少三家且有首尾报价的目标板块")
        evidence = self.graph.business_evidence(self.days[-1], chosen["category"], chosen["symbols"])
        members = [dict(symbol=s, name=self.graph.companies[s]["name"], return_pct=100*returns[s],
                        filing=evidence[s]) for s in chosen["symbols"]]
        return dict(**self.meta, start=self.days[-21], ranking=rows, selected=chosen["category"],
                    members=members, excluded=sorted(set(self.graph.companies)-returns.keys()))

    def flows(self, window=5):
        if window not in (1, 5, 20):
            raise ValueError("资金流窗口支持1、5、20日")
        raw = json.loads((self.data / "flows.json").read_text("utf8"))
        days = self.days[-window:]
        totals = {}
        for symbol, source in raw["series"].items():
            if all(d in source["net"] for d in days):
                totals[symbol] = sum(source["net"][d] for d in days)
        if not totals:
            raise ValueError("资金流快照未覆盖所需交易日")
        groups, _ = self.rank(len(self.days)-1)
        for row in groups:
            missing = sorted(set(row["symbols"]) - totals.keys())
            values = {s: totals.get(s) for s in row["symbols"]}
            row.update(missing=missing, by_symbol_cny=values,
                       net_cny=None if missing else sum(values.values()),
                       inflow_count=None if missing else sum(v > 0 for v in values.values()))
        return dict(**self.meta, flow_snapshot=raw["snapshot"], start=days[0], window=window,
                    sectors=groups, basis="东方财富主力净额（大单和超大单），元。按20日涨幅排序，板块交叉勿加总，不能识别交易者身份。")

    def pairs_view(self):
        matched = []
        for a, h in self.pairs.items():
            common = sorted(self.price[a].keys() & self.price[h].keys())
            if len(common) < 21:
                continue
            start, end = common[-21], common[-1]
            ar, hr = (100*self.change(s, start, end) for s in (a, h))
            matched.append(dict(a=a, hk=h, name=self.graph.companies[a]["name"], start=start, end=end,
                                categories=sorted(self.graph.categories_at(end).get(a, [])),
                                a_pct=ar, hk_pct=hr, gap_pp=ar-hr))
        return dict(**self.meta, pairs=matched, basis="仅用截止日已有证据的映射；各对最近20个共同交易日，本币收益率差，未换汇，非溢价或套利")

    def replay(self, year, cost_bps=10):
        if year not in (2025, 2026) or not 0 <= cost_bps <= 100:
            raise ValueError("年份限2025/2026，单边成本0至100基点")
        indices = [i for i in range(20, len(self.days)-6)
                   if self.days[i].startswith(str(year)) and self.days[i+6].startswith(str(year))]
        if not indices:
            raise ValueError("无完整持有期")
        ledger = []
        missing = {}
        halts = json.loads((self.data / "replay_halts.json").read_bytes())
        gaps = []
        nav = dict(graph=1., momentum=1., equal=1.)
        peak, dd = nav.copy(), dict.fromkeys(nav, 0.)
        for i in indices[::5]:
            rows, returns = self.rank(i)
            if not rows:
                raise ValueError("无可用板块")
            leader = rows[0]
            basket = leader["symbols"]
            entry, exit_day = self.days[i+1], self.days[i+6]
            period = dict(signal=self.days[i], entry=entry, exit=exit_day, category=leader["category"])
            for key, stocks in dict(graph=basket, momentum=sorted(returns, key=lambda s: (-returns[s], s))[:len(basket)],
                                    equal=sorted(returns)).items():
                absent = [(s, d) for s in stocks for d in (entry, exit_day) if d not in self.price[s]]
                if absent:
                    missing.setdefault(key, []).append([entry, exit_day])
                    for s, d in absent:
                        gap = dict(portfolio=key, period=len(ledger)+1, symbol=s, day=d,
                                   side="entry" if d == entry else "exit", reason="缺报价")
                        halt = halts.get(s)
                        if (halt and halt["start"] <= d < halt["resumed"]
                                and halt["available_at"] <= self.days[-1]):
                            gap.update(reason="停牌", evidence=halt)
                        gaps.append(gap)
                if key in missing:
                    period[key] = None
                    continue
                gross = mean(self.change(s, entry, exit_day) for s in stocks)
                net = (1+gross)*(1-cost_bps/10000)/(1+cost_bps/10000)-1
                nav[key] *= 1+net
                peak[key] = max(peak[key], nav[key])
                dd[key] = max(dd[key], 1-nav[key]/peak[key])
                period[key] = dict(symbols=stocks, net_pct=net*100, nav=nav[key])
            ledger.append(period)
        return dict(**self.meta, cost_bps=cost_bps, periods=len(ledger), first=ledger[0]["entry"],
                    last=ledger[-1]["exit"], missing_quotes=missing, quote_gaps=gaps, net_pct={k: None if k in missing else (v-1)*100 for k,v in nav.items()},
                    period_drawdown_pct={k: None if k in missing else v*100 for k,v in dd.items()}, ledger=ledger,
                    assumptions="20日等权最强业务组，次日收盘入场，每5日全换；同池同数动量及同池等权。忽略整手、涨跌停及冲击，仅期末回撤。")


if __name__ == "__main__":
    r = Rotation(Path(__file__).resolve().parents[1]/"data", "2026-12-11")
    print(json.dumps([r.sectors(), r.pairs_view(), r.replay(2025), r.replay(2026)], ensure_ascii=False, indent=2))
