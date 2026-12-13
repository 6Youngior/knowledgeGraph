"""Opt-in quote overlay. Never write into historical features or forecast archives."""
import math
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx
from market_catalog import directory, links

CHINA = ZoneInfo("Asia/Shanghai")
IFIND = "https://quantapi.51ifind.com/api/v1/real_time_quotation"


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError("没有有效报价")
    return number


def parse_tencent(raw, symbol):
    code, market = symbol.split(".")
    key = market.lower()+code
    fields = raw.decode("gb18030").strip().split("~")
    if len(fields)<41 or not fields[0].startswith("v_"+key+'="') or fields[2]!=code:
        raise ValueError("行情缺失或返回代码不匹配")
    if fields[40]:
        raise ValueError("停牌或当前无有效行情")
    pattern = "%Y/%m/%d %H:%M:%S" if market=="HK" else "%Y%m%d%H%M%S"
    timestamp = datetime.strptime(fields[30], pattern).replace(tzinfo=CHINA)
    change = float(fields[32])
    if not math.isfinite(change):
        raise ValueError("涨跌幅为空")
    return dict(provider="腾讯行情", price=positive(fields[3]), day_pct=change,
                quote_time=timestamp.isoformat(), note="可能延迟，休市时为最近报价")


def parse_ifind(raw, symbol):
    if raw.get("errorcode") != 0:
        raise ValueError("iFinD 拒绝请求，请检查授权、行情权限和额度")
    for item in raw.get("tables") or []:
        if item.get("thscode") != symbol:
            continue
        prices = item["table"]["latest"]
        times = item.get("time") or raw.get("time")
        stamp = times[-1] if isinstance(times,list) else times
        return dict(provider="同花顺 iFinD", price=positive(prices[-1]), day_pct=None,
                    quote_time=stamp if isinstance(stamp, str) else None, note="时效取决于账户行情权限")
    raise ValueError("iFinD 未返回该证券")


def latest_quote(data, ceiling, symbol, provider="tencent"):
    now = datetime.now(CHINA)
    if os.getenv("FINGRAPH_OFFLINE")=="1" or date.fromisoformat(str(ceiling)) < now.date():
        raise ValueError("离线或历史模式禁用联网行情")
    symbol = symbol.strip().upper()
    stock = next((r for r in directory(data, ceiling)["stocks"] if r["symbol"] == symbol), None)
    if not stock:
        raise ValueError("请使用名录中的完整证券代码")
    token = os.getenv("IFIND_ACCESS_TOKEN","").strip()
    if provider=="ifind" and not token:
        raise ValueError("尚未配置同花顺 iFinD 授权，请点击同花顺链接，或选择腾讯行情")
    if provider not in ("tencent", "ifind"):
        raise ValueError("不支持此行情源")
    try:
        if provider=="ifind":
            r = httpx.post(IFIND, headers={"access_token":token,"ifindlang":"cn"},
                           json={"codes":symbol,"indicators":"latest"},timeout=8)
            quote = parse_ifind(r.raise_for_status().json(),symbol)
        else:
            ticker = symbol[-2:].lower()+symbol.split(".")[0]
            r = httpx.get("https://qt.gtimg.cn/q="+ticker,timeout=8)
            quote = parse_tencent(r.raise_for_status().content,symbol)
    except (httpx.HTTPError, KeyError, IndexError, TypeError, UnicodeError) as exc:
        raise ValueError("行情源暂不可用，请稍后重试或跳转同花顺") from exc
    return dict(**quote,symbol=symbol,currency=stock["currency"],links=links(symbol),
                fetched_at=datetime.now(CHINA).isoformat(timespec="seconds"))
