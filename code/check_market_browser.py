"""Run against a local offline service. No live quote, model, or external requests.

    python code/check_market_browser.py --base http://127.0.0.1:8000
    python code/check_market_browser.py --browser firefox

The HTTP errors are injected once on desktop. Successful responses, including
the graph, evidence, prices, and capital histories, always come from the app.
"""
import argparse
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def check(browser, base, width, height, out):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN",
                            reduced_motion="reduce", service_workers="block")
    page.set_default_timeout(25000)
    errors, forbidden, market, capital = [], [], [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    at = page.locator
    rehearse = width == 1440

    def intercept(route):
        req = route.request
        url = urlsplit(req.url)
        if url.netloc != urlsplit(base).netloc or (
                req.method != "GET" and url.path != "/api/research/chat/inspect"):
            forbidden.append((req.method, url.path))
            return route.abort()
        if url.path in ("/api/market-explorer", "/api/market-capital"):
            calls = market if url.path.endswith("explorer") else capital
            calls.append(url.query)
            if rehearse and len(calls) == 1:
                return route.fulfill(status=503, json={"detail": "Offline recovery check"})
        return route.continue_()

    page.route("**/*", intercept)
    page.goto(base + "/chat")
    expect(at("#chat-status")).to_have_text("离线查证")
    at("[data-chat-question]").nth(3).click()
    at(".compare-leaders").click()
    expect(at("#tool-folio .ink-chart svg path[stroke]")).to_have_count(4)
    assert at("#tool-folio a[href*='#page=']").count() > 0
    at(".back-to-case").click()
    expect(at("#tool-folio")).to_be_hidden()
    at('.workspace-header a[href="/watchlist"]').click()
    if rehearse:
        expect(at("#notice")).to_contain_text("读取失败")
        print("Initial error:", at("#date").inner_text(), "export enabled:", at("#export").is_enabled(),
              "retry buttons:", at("#notice button").count())
        expect(at("#date")).not_to_contain_text("读取")
        expect(at("#export")).to_be_disabled()
        expect(at("#import")).to_be_disabled()
        at("#notice button").click()
    expect(at("#workspace")).to_be_visible(timeout=25000)
    expect(at("#coverage")).to_contain_text("个证券代码")
    expect(at("#export")).to_be_enabled()
    expect(at("#import")).to_be_enabled()
    assert market == ["compact=true"] * (2 if rehearse else 1) and capital == []
    at("#search").fill("688256.SH")
    at("#catalog .row button:first-child").filter(has_text="寒武纪").first.click()
    expect(at("#detail .heading")).to_contain_text("688256.SH")
    at("#views").get_by_text("资金流向", exact=True).click()
    if rehearse:
        expect(at("#layer")).to_contain_text("资金历史暂时没加载成功")
        at("#layer").get_by_text("重试", exact=True).click()
    at(".sourceTabs").get_by_text("融资净买入", exact=True).click()
    expect(at("#layer .netList button").first).to_be_visible()
    expect(at("#layer .netList")).to_contain_text("寒武纪")
    assert len(capital) == (2 if rehearse else 1)
    if out:
        page.screenshot(path=out / f"funds-{width}.png")
    at("#views").get_by_text("板块轮动", exact=True).click()
    expect(at("#layer")).to_contain_text("资金与涨跌的时间关系")
    assert len(capital) == (2 if rehearse else 1), "Funding history fetched twice"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
    print(f"{width}×{height}: {at('#coverage').inner_text()}, capital reused; no live requests")
    at("#home").click()
    expect(at(".workbench-link")).to_have_attribute("href", "/chat")
    assert not errors and not forbidden, (errors, forbidden)
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", choices=("chromium", "firefox"), default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("本检查只用于本机服务。")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable)
        try:
            for width, height in ((1440, 900), (390, 844), (320, 640)):
                check(browser, args.base.rstrip("/"), width, height, args.out)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
