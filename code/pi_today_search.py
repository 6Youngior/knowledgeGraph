"""Beijing-day capability and bounded, unverified search citations."""
import os

from fastapi import HTTPException

import public_search


def capability(available=True):
    today = public_search.now().date().isoformat()
    enabled = (available is True and os.getenv("FINGRAPH_WEB_CHAT") == "1"
               and not os.getenv("FINGRAPH_AS_OF") and not os.getenv("FINGRAPH_DEMO_DATE")
               and os.getenv("FINGRAPH_OFFLINE", "0") == "0"
               and os.getenv("FINGRAPH_PINNED_AS_OF", "0") == "0")
    return {"today": today, "enabled": enabled,
            "web_search": enabled and public_search.search_mode(today) == "open-websearch"}


def require_today(day):
    state = capability()
    if not state["enabled"]:
        raise HTTPException(403, "当前服务只允许固定日期研究。")
    if day != state["today"]:
        raise HTTPException(409, "仅支持北京时间当日。请刷新页面后重新发送。")
    return state


def web_sources(data, day):
    if (not isinstance(data, dict) or data.get("as_of") != day or data.get("untrusted") is not True
            or data.get("status") != "ok" or not isinstance(data.get("results"), list)):
        return []
    output = []
    for row in data["results"][:5]:
        if not isinstance(row, dict):
            continue
        url, stamp = row.get("url"), row.get("retrieved_at")
        if not public_search._source(url) or not isinstance(stamp, str) or not stamp.startswith(day + "T"):
            continue
        title = public_search._text(row.get("title"), 120)
        if title:
            output.append({"title": title, "url": url, "snippet": public_search._text(row.get("snippet"), 280),
                           "retrieved_at": stamp})
    return output
