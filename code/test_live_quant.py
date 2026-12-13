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
