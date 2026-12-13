"""Dated A-share close windows for Agent research, never forecast features."""
from datetime import date, timedelta
import json
import math

from forecast_replay import ForecastReplay


def _visible(data_dir, cutoff, universe):
    """Keep a common calendar, excluding HK sessions and unknown securities."""
    archive = json.loads((data_dir / "rotation.json").read_bytes())
    rows = {}
    days = set()
    for symbol in universe:
        item = archive["series"].get(symbol)
        if not item or item.get("field") not in ("qfqday", "day"):
            continue
        closes = {}
        for day, value in item["closes"]:
            if not isinstance(day, str) or day > cutoff:
                continue
            if date.fromisoformat(day).isoformat() != day or day in closes:
                raise ValueError("日线日期或重复记录无效")
            if type(value) in (int, float) and math.isfinite(value) and value > 0:
                closes[day] = value
                days.add(day)
        rows[symbol] = (item["field"], closes)
    return sorted(days), rows


def _newer(data_dir, cutoff, universe, previous):
    if cutoff <= previous:
        return None
    try:
        days, rows = _visible(data_dir, cutoff, universe)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        return None
    return (days, rows) if days and days[-1] > previous else None


def latest_day(data_dir, cutoff, universe):
    """Most recent observation, not the snapshot timestamp or a prediction date."""
    previous = ""
    try:
        replay = ForecastReplay(data_dir, cutoff)
        previous = replay.market_context(cutoff, [], 5)["price_as_of"]
    except (ValueError, TypeError, KeyError, OSError):
        pass
    recent = _newer(data_dir, cutoff, universe, previous)
    return recent[0][-1] if recent else previous or None


def price_window(replay, cutoff, universe, symbols, lookback):
    """Choose one price basis per window: never splice two vendors mid-chart."""
    if type(lookback) is not int or not 5 <= lookback <= 60 or cutoff > replay.ceiling:
        raise ValueError("研究日或窗口无效")
    previous = replay.forecast.get("market_as_of") or ""
    recent = _newer(replay.data_dir, cutoff, universe, previous)
    if recent:
        days, rows = recent
        dates = days[-lookback-1:]
        stocks = []
        for symbol in symbols:
            field, prices = rows.get(symbol, (None, {}))
            basis = {"day": "普通日线", "qfqday": "前复权"}.get(field, "无行情")
            stocks.append({"symbol": symbol, "adjustment": basis,
                           "close": [prices.get(day) for day in dates]})
        bases = {r["adjustment"] for r in stocks}
        values = {"as_of": cutoff, "price_as_of": dates[-1], "dates": dates, "stocks": stocks,
                  "adjustment": next(iter(bases)) if len(bases) == 1 else "按证券区分",
                  "source": "腾讯日线归档"}
    else:
        try:
            values = replay.market_context(cutoff, symbols, lookback)
        except (ValueError, TypeError, KeyError, OSError):
            return {"as_of": cutoff, "price_as_of": None, "dates": [], "stocks": [],
                    "status": "unavailable", "lookback": lookback, "full_calendar": False,
                    "note": "研究日及以前没有可用的日线归档，不能判断走势。"}
        values["source"] = "原预测档案"
        for row in values["stocks"]:
            row["adjustment"] = "前复权"
    if not any(any(row["close"]) for row in values["stocks"]):
        return {"as_of": cutoff, "price_as_of": None, "dates": [], "stocks": [],
                "status": "unavailable", "lookback": lookback, "full_calendar": False,
                "note": "所选证券在此窗口没有可用收盘价，不能判断走势。"}
    end = date.fromisoformat(values["price_as_of"])
    day = date.fromisoformat(cutoff)
    friday = day - timedelta(days=day.weekday()-4) if day.weekday()>=5 else day
    values["status"] = "current" if end == day else "weekend" if end == friday else "stale"
    values["note"] = "历史快照回放，非实时。前复权为归档口径，非当时留存；无成交量，不得推断放量或缩量。"
    values["volume_available"] = False
    for row in values["stocks"]:
        prices = row["close"]
        row["last_observation"] = next((d for d, p in reversed(list(zip(values["dates"], prices))) if p), None)
        for n in (1, 5, 20):
            base = prices[-n-1] if len(prices) > n else None
            row[f"return_{n}d_pct"] = round((prices[-1]/base-1)*100, 6) if base and prices[-1] else None
    return values



def history_result(replay, cutoff, companies, symbols, lookback):
    values = price_window(replay, cutoff, companies, symbols, lookback)
    if values["status"] == "unavailable":
        return values
    days = values["dates"]
    if not days or days != sorted(set(days)) or days[-1] > cutoff:
        raise ValueError("行情日期不符合研究时点")
    complete = len(days) == lookback + 1
    for row in values["stocks"]:
        prices = row["close"]
        if len(prices) != len(days):
            raise ValueError("行情与交易日历不一致")
        row["name"] = companies[row["symbol"]]["name"]
        base = prices[0]
        row["change_pct"] = [round((p / base - 1) * 100, 6) if p and base else None for p in prices]
        row["window_return_pct"] = row["change_pct"][-1] if complete else None
        row["max_drawdown_pct"] = None
        # Never infer a path-dependent statistic across missing sessions.
        if complete and all(prices):
            peak, worst = base, 0
            for price in prices:
                peak = max(peak, price)
                worst = min(worst, price / peak - 1)
            row["max_drawdown_pct"] = round(100 * worst, 6)
    return {**values, "lookback": lookback, "full_calendar": complete}
