"""Point-in-time regression tests for the on-demand research tools; no external services."""
import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

import live_quant as quant

DATA = Path(__file__).resolve().parents[1] / "data"
END = "2026-12-11"


def forecast(day=END, symbols=None, peers=None, business=""):
    return quant.live_forecast(DATA, END, day, symbols if symbols is not None else ["中际旭创"],
                               peers, business)


def intercept(change):
    """Alter an input in memory, and refuse any read of saved signals or outcomes."""
    read = Path.read_bytes

    def checked(path):
        if path.name in {"forecast.json", "outcomes.json", "public_signals.json", "public_result.json"}:
            raise AssertionError(f"unexpected replay lookup: {path.name}")
        raw = read(path)
        if path.name in {"rotation.json", "market_prices_history.json", "frozen_model.json"}:
            doc = json.loads(raw)
            change(path.name, doc)
            return json.dumps(doc).encode()
        return raw
    return patch.object(Path, "read_bytes", checked)


class LiveQuantForecastTests(unittest.TestCase):
    def test_cut_training_archive_reproduces_the_frozen_fit(self):
        from audit_live_quant import fit_proof
        from shadow_model import read_archive
        proof = fit_proof(quant._market(DATA, END).model, *read_archive(DATA))
        self.assertEqual(proof["model_sha256"], quant.COEFFICIENTS)
        self.assertEqual(proof["last_label"], "2024-12-30")
        self.assertEqual(proof["rows"], sum(proof["peer_counts"].values()))

    def test_diagnostic_direction_uses_all_paired_labels_and_does_not_reward_ties(self):
        from audit_live_quant import score
        row = {"with_graph_5d_pct": 2, "price_only_5d_pct": -1}
        audit = score([(END, row, y) for y in (-1, 0, 1)])
        self.assertEqual(audit["n"], 3)
        self.assertEqual(audit["graph"]["hits"], 1)
        self.assertEqual(audit["price"]["hits"], 1)
        self.assertIsNone(audit["graph"]["mean_spearman"])
        self.assertEqual(audit["graph"]["mae_pp"], 2.0)

    def test_own_refit_and_peer_terms_reconcile_without_forecast_calibration_claims(self):
        result = forecast(symbols=["中际旭创", "寒武纪"])
        self.assertEqual(result["model"]["training_peer_count_range"], [0, 6])
        self.assertIn("方向校准", result["model"]["warning"])
        self.assertEqual([r["peer_count_extrapolated"] for r in result["predictions"]], [True, False])
        for row in result["predictions"]:
            self.assertAlmostEqual(sum(row["attribution_5d_pp"].values()), row["graph_minus_price_pp"], 5)
        a = forecast(peers=["新易盛", "光迅科技"])["predictions"][0]["attribution_5d_pp"]
        b = forecast(peers=["新易盛"])["predictions"][0]["attribution_5d_pp"]
        self.assertEqual(a["own_refit"], b["own_refit"])
        self.assertAlmostEqual(a["peer_count"] - b["peer_count"], .214013, 6)

    def test_reject_backdated_filing_only_once_visible(self):
        graph = quant.expanded_graph(DATA)
        last = max(graph.reports.values(), key=lambda x: x["available_at"])
        self.assertGreater(last["available_at"], "2026-08-25")
        last["published_at"] = "2027-01-01"
        with patch.object(quant, "expanded_graph", return_value=graph):
            self.assertEqual(forecast("2026-08-25", ["寒武纪"])["status"], "ok")
            self.assertEqual(forecast()["status"], "unavailable")
            self.assertEqual(replay(business="transceiver")["status"], "unavailable")

    def test_recompute_peer_subset_on_same_price_path(self):
        both = forecast(peers=["新易盛", "光迅科技"], business="transceiver")
        one = forecast(peers=["300502"], business="光模块")
        self.assertEqual(both["status"], "ok")
        self.assertEqual(both["model"]["last_label_allowed"], "2024-12-31")
        self.assertLess(both["model"]["last_label_allowed"], both["feature_start"])
        a, b = both["predictions"][0], one["predictions"][0]
        self.assertEqual(a["peers"], ["002281.SZ", "300502.SZ"])
        self.assertEqual(b["peers"], ["300502.SZ"])
        self.assertEqual(a["price_only_forecast_pct"], b["price_only_forecast_pct"])
        self.assertNotEqual(a["forecast_pct"], b["forecast_pct"])
        self.assertEqual(a["inputs"]["peer_count"], 2)
        self.assertEqual(a["with_graph_5d_pct"], a["forecast_pct"][-1])
        self.assertEqual(a["price_only_5d_pct"], a["price_only_forecast_pct"][-1])
        self.assertNotEqual(both["calculation_id"], one["calculation_id"])
        self.assertEqual({r["symbol"] for r in both["evidence"]}, set(a["peers"] + [a["symbol"]]))
        for r in both["evidence"]:
            self.assertTrue(r["url"].startswith("https://") and r["page"] and r["quote"])
            self.assertLessEqual(r["available_at"], END)

    def test_number_is_from_this_run_not_replay(self):
        model = json.loads((DATA / "shadow_trial/frozen_model.json").read_bytes())
        series = json.loads((DATA / "rotation.json").read_bytes())["series"]

        def close(s):
            return [p for d, p in series[s]["closes"] if d <= END][-21:]

        def change(p, n):
            return p[-1] / p[-1-n] - 1

        own, peer = close("300308.SZ"), close("300502.SZ")
        daily = [b / a - 1 for a, b in zip(own, own[1:])]
        volatility = math.sqrt(sum((v - sum(daily)/20) ** 2 for v in daily) / 20)
        x = [change(own, 1), change(own, 5), change(own, 20), volatility,
             change(peer, 5), change(peer, 20), 1]
        z = [(v - m) / sd for v, m, sd in zip(x, model["mean"], model["sd"])]
        with intercept(lambda name, doc: None):
            result = forecast(peers=["新易盛"])["predictions"][0]
        for key, mode in [("forecast_pct", "with_graph"), ("price_only_forecast_pct", "price_only")]:
            coeff = model["coefficients"][mode]
            self.assertEqual(len(result[key]), 5)
            for k, pct in enumerate(result[key]):
                expected = model["intercept"][k] + sum(v*b[k] for v, b in zip(z, coeff))
                self.assertAlmostEqual(pct, expected * 100, places=6)

        def bump(name, doc):
            if name == "rotation.json":
                doc["series"]["300502.SZ"]["closes"][-1][1] *= 1.1

        with intercept(bump):
            changed = forecast(peers=["新易盛"])["predictions"][0]
        self.assertNotEqual(changed["forecast_pct"], result["forecast_pct"])
        self.assertEqual(changed["price_only_forecast_pct"], result["price_only_forecast_pct"])

    def test_no_future_quotes_or_future_membership(self):
        before = forecast("2026-08-24", ["寒武纪"], business="ai-chip")
        after = forecast("2026-08-25", ["寒武纪"], business="ai-chip")
        self.assertNotIn("688049.SH", before["predictions"][0]["peers"])
        self.assertIn("688049.SH", after["predictions"][0]["peers"])
        self.assertTrue(all(r["available_at"] <= "2026-08-24" for r in before["evidence"]))

        def remove_future(_, doc):
            for entry in doc.get("series", {}).values():
                entry["closes"] = [point for point in entry["closes"] if point[0] <= "2026-08-24"]

        with intercept(remove_future):
            self.assertEqual(before, forecast("2026-08-24", ["寒武纪"], business="ai-chip"))
        self.assertEqual(forecast("2026-04-07", peers=["新易盛"])["status"], "unavailable")

    def test_excludes_without_making_up_peers_or_closes(self):
        no_match = forecast(peers=["寒武纪", "新易盛"])
        self.assertEqual(no_match["status"], "unavailable")
        self.assertNotIn("predictions", no_match)
        with self.assertRaises(ValueError):
            forecast(peers=["300308.SZ"])

        def drop(name, doc):
            if name == "rotation.json":
                doc["series"]["300502.SZ"]["closes"].pop(-3)

        with intercept(drop):
            # Explicitly selected peers are not silently dropped or swapped for others.
            for peers in [["新易盛"], ["新易盛", "光迅科技"]]:
                self.assertEqual(forecast(peers=peers)["status"], "unavailable")
            result = forecast(symbols=["中际旭创", "新易盛"])
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["predictions"][0]["missing_peer_prices"], ["300502.SZ"])
            self.assertEqual(result["excluded"][0]["symbol"], "300502.SZ")

    def test_expanded_companies_and_common_request_validation(self):
        newer = forecast(symbols=["英威腾"], business="UPS")
        self.assertIn("002518.SZ", newer["predictions"][0]["peers"])
        self.assertEqual(forecast(symbols=["浪潮信息"], business="AI服务器")["business"], "ai-server")
        self.assertEqual(forecast("2025-01-10")["status"], "unavailable")
        self.assertEqual(forecast("2024-12-01")["status"], "unavailable")
        for params in [{"day": "2026-12-12"}, {"day": "20261211"}, {"symbols": []},
                       {"symbols": ["中际旭创", "300308"]}, {"peers": []}, {"business": "未知业务"}]:
            with self.subTest(params=params), self.assertRaises(ValueError):
                forecast(**params)
        weekend = quant.live_forecast(DATA, "2026-12-13", "latest", ["寒武纪"])
        self.assertEqual(weekend["as_of"], END)
        self.assertEqual(weekend["requested_as_of"], "2026-12-13")
        self.assertEqual(quant.live_forecast(DATA, "2027-01-20", "2027-01-19", ["寒武纪"])["status"],
                         "unavailable")

    def test_untrusted_model_abstains(self):
        def edit(name, doc):
            if name == "frozen_model.json":
                doc["coefficients"]["with_graph"][1][1] = 123
        with intercept(edit):
            result = forecast()
        self.assertEqual(result["status"], "unavailable")
        self.assertNotIn("predictions", result)


def replay(**options):
    return quant.live_backtest(DATA, END, "latest", **options)


class LiveQuantBacktestTests(unittest.TestCase):
    def test_review_flags_do_not_rewrite_simulated_fills(self):
        case = replay(business="transceiver", top_k=2)
        self.assertGreater(case["extrapolated_candidate_windows"], 0)
        self.assertGreater(case["results"]["equal_weight"]["orders_needing_review"], 0)
        with patch.object(quant, "block", return_value=None):
            unchecked = replay(business="transceiver", top_k=2)
        self.assertEqual(case["windows"], unchecked["windows"])
        for mode, row in case["results"].items():
            self.assertEqual(unchecked["results"][mode]["orders_needing_review"], 0)
            self.assertEqual(row["nav"], unchecked["results"][mode]["nav"])

    def test_cap_pi_output_without_corrupting_results(self):
        result = forecast(symbols=["光迅科技", "长芯博创", "神州数码", "华工科技", "海光信息", "浪潮信息"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["predictions"]), 6)
        self.assertTrue(result["evidence_truncated"])
        for row in result["predictions"]:
            self.assertTrue(any(r["symbol"] == row["symbol"] for r in result["evidence"]))
        self.assertLessEqual(len(json.dumps(result, indent=2, ensure_ascii=False).encode()), 19 * 1024)
        names = ["寒武纪", "海光信息", "中际旭创", "光迅科技", "新易盛", "浪潮信息",
                 "神州数码", "长芯博创", "华工科技", "英威腾", "科士达", "英维克"]
        long = replay(symbols=names, lookback=120, top_k=10)
        self.assertEqual(long["status"], "ok")
        self.assertEqual(len(long["dates"]), 25)
        self.assertEqual(len(long["results"]["with_graph"]["nav"]), 25)
        self.assertLessEqual(len(json.dumps(long, indent=2, ensure_ascii=False).encode()), 19 * 1024)

    def test_strategy_decisions_dont_consume_future_prices(self):
        # Independently price one full trade; gross return is T+1 to T+5, not T to T+5.
        names = ["寒武纪", "海光信息"]
        gross = replay(symbols=names, lookback=5, cost_bps=0)
        net = replay(symbols=names, lookback=5, cost_bps=10)
        self.assertEqual(gross["windows"], net["windows"])
        window = gross["windows"][0]
        self.assertEqual((window["signal"], window["entry"], window["exit"]),
                         ("2026-12-04", "2026-12-07", "2026-12-11"))
        quote = json.loads((DATA / "rotation.json").read_bytes())["series"]
        signal = forecast(window["signal"], names)
        for mode, field in [("with_graph", "with_graph_5d_pct"), ("price_only", "price_only_5d_pct")]:
            best = max(signal["predictions"], key=lambda r: r[field])["symbol"]
            self.assertEqual([best], window[mode])
            series = dict(quote[best]["closes"])
            rel = series[window["exit"]] / series[window["entry"]]
            expected = 95 * (rel - 1)
            fees = 950000 * .001 * (1 + rel)
            self.assertAlmostEqual(gross["results"][mode]["net_return_pct"], expected, places=6)
            self.assertEqual(gross["results"][mode]["cost_cny"], 0)
            self.assertAlmostEqual(net["results"][mode]["cost_cny"], fees, places=2)
            self.assertAlmostEqual(net["results"][mode]["net_return_pct"], expected - fees / 10000, places=6)

        def bump(name, doc):
            if name == "rotation.json":
                doc["series"]["688041.SH"]["closes"][-1][1] *= 1.1

        with intercept(bump):
            rerun = replay(symbols=names, lookback=5, cost_bps=10)
        self.assertEqual(net["windows"], rerun["windows"])
        self.assertNotEqual(net["results"]["equal_weight"], rerun["results"]["equal_weight"])

    def test_each_period_uses_its_own_graph_and_shared_eligibility(self):
        result = replay(business="UPS", lookback=120)
        self.assertEqual(result["window_count"], 24)
        self.assertGreater(result["cash_windows"], 0)
        self.assertGreater(result["invested_windows"], 0)
        self.assertEqual(len(result["windows"]), 24)
        for i, row in enumerate(result["windows"]):
            self.assertEqual(row["signal"], result["dates"][i])
            self.assertEqual(row["exit"], result["dates"][i + 1])
            self.assertTrue(row["signal"] < row["entry"] < row["exit"] <= END)
            if row["status"] == "cash":
                self.assertNotIn("with_graph", row)
                for stats in result["results"].values():
                    self.assertEqual(stats["nav"][i], stats["nav"][i + 1])
            else:
                self.assertGreater(row["eligible"], 1)
        self.assertEqual(result["results"]["with_graph"]["orders"], 2 * result["invested_windows"])
        for stats in result["results"].values():
            self.assertLessEqual(stats["max_drawdown_pct"], 0)
            self.assertAlmostEqual(stats["net_return_pct"], 100 * (stats["nav"][-1] - 1), places=5)

    def test_missing_held_close_blocks_whole_comparison(self):
        def drop(name, doc):
            if name == "rotation.json":
                doc["series"]["688256.SH"]["closes"].pop(-3)
        with intercept(drop):
            result = replay(symbols=["海光信息", "寒武纪"], lookback=5)
        self.assertEqual(result["status"], "unavailable")
        self.assertNotIn("results", result)
        self.assertIn("688256.SH", result["reason"])

    def test_per_order_minimum_and_daily_drawdown_not_just_terminal_nav(self):
        marks, cost = quant._round_trip(1000, ["a", "b"], [1, 2, 3],
                                        {"a": {1: 1, 2: .2, 3: 1}, "b": {1: 1, 2: .2, 3: 1}}, 1)
        self.assertEqual(cost, 20)
        for mark, expected in zip(marks, [990, 230, 980], strict=True):
            self.assertAlmostEqual(mark, expected, places=8)
        graph = replay(symbols=["海光信息", "寒武纪"], lookback=5, cost_bps=0)["results"]["with_graph"]
        self.assertGreater(graph["net_return_pct"], 0)
        self.assertLess(graph["max_drawdown_pct"], 0)

    def test_reject_invalid_strategy_parameters(self):
        for kw in [{"top_k": 0}, {"top_k": 11}, {"lookback": 121}, {"lookback": 11},
                   {"cost_bps": -1}, {"cost_bps": 101}, {"cost_bps": False}]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                replay(business="AI服务器", **kw)
        for kw in [{}, {"symbols": ["浪潮信息"]}, {"symbols": ["寒武纪", "海光信息"], "top_k": 2}]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                replay(**kw)
        self.assertEqual(quant.live_backtest(DATA, END, "2026-07-20", business="ups")["status"],
                         "unavailable")
        with self.assertRaises(ValueError):
            quant.live_backtest(DATA, "2026-11-30", END, business="ups")
