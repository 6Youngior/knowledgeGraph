"""Browser check against a local FinGragh server. No model traffic or write actions.

    pip install playwright
    playwright install chromium firefox
    python code/check_research_browser.py --browser chromium
    python code/check_research_browser.py --browser firefox
    python code/check_research_browser.py --browser msedge

Use a disposable local server; model endpoints are intercepted before navigation.
The browser receives actual /inspect tool responses and simulated model text.
"""
import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def fits(page):
    spills = page.evaluate("""() => Array.from(document.querySelectorAll(
        'html,.research-turn,.folio-scroll,.desk-body,.plot-board,.tool-folio,.ink-chart,.artifact'
        )).filter(n => n.clientWidth && n.scrollWidth > n.clientWidth + 2)
        .map(n => [n.id || n.className, n.scrollWidth, n.clientWidth])""")
    assert not spills, spills


def check(browser, base, width, height, out):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN",
                            reduced_motion="reduce", service_workers="block")
    page.set_default_timeout(12500)
    at = page.locator
    errors, requests, unexpected = [], [], []
    outcomes = []
    available, failure = False, False
    page.on("pageerror", lambda e: errors.append(str(e)))

    def route_handler(route):
        req, url = route.request, urlsplit(route.request.url)
        if url.netloc != urlsplit(base).netloc:
            return route.abort()
        if url.path.endswith("/outcome"):
            outcomes.append(url.path)
        if url.path == "/api/research/chat/status":
            return route.fulfill(json={"available": available})
        if url.path == "/api/research/chat" and available:
            requests.append(req.post_data_json)
            if failure == 429:
                return route.fulfill(status=429, json={"detail": "模型接口限流或额度不足，请稍后重试或核对账户。"})
            if failure:
                return route.fulfill(status=502, json={"detail": "离线故障演练", "partial": fixture})
            return route.fulfill(json={
                **fixture,
                "answer": "### 离线协议测试\n\n|字段|内容|\n|---|---|\n|公司|寒武纪|\n\n"
                          "<img src=x onerror=alert(1)> [无效链接](javascript:alert(1))",
                "evidence": [*fixture.get("evidence", []),
                             {"url": "javascript:alert(1)", "page": 1, "available_at": "2025-01-01"},
                             {"url": "https://static.cninfo.com.cn/unseen.pdf",
                              "page": 999, "available_at": "2030-01-01"}],
                "artifacts": [*fixture["artifacts"], {"type": "graph", "nodes": None},
                              {**fixture["artifacts"][0], "as_of": "2030-01-01"}],
            })
        if req.method != "GET" and url.path != "/api/research/chat/inspect":
            unexpected.append((req.method, url.path))
            return route.abort()
        return route.continue_()

    page.route("**/*", route_handler)
    page.route("**/api/forecast/course-backtest", lambda route: route.fulfill(status=503), times=1)
    page.goto(base + "/", wait_until="networkidle")
    expect(at("#chat-status")).to_have_text("离线查证")
    expect(at("#stock-symbol")).to_have_text("688256.SH")
    expect(at("#actual-value")).to_have_text("—")
    at("#f02 summary").press("Enter")
    expect(at("#f02 ol a")).to_have_count(9)
    expect(at("#f02 .ledger-pages p a")).to_have_count(2)
    expect(at("#f02 ol li").last).to_contain_text("2023 年报 12")
    fits(page)
    at("#f02 summary").press("Enter")
    slider = at("#evidence-slider")
    expect(at("#cutoff-links a")).to_have_count(1)
    expect(at("#evidence-cutoff-quote")).to_have_text("")
    slider.press("ArrowRight")
    expect(at("#evidence-cutoff")).to_have_value("2026-08-19")
    expect(at("#cutoff-links a")).to_have_count(2)
    expect(at("#evidence-cutoff-quote")).to_contain_text("光模块代工服务")
    assert at("#evidence-cutoff-source").get_attribute("href").endswith("#page=12")
    at("#week-dates button").last.click()
    expect(at("#evidence-cutoff-result")).to_contain_text("21 日")
    at("#evidence-cutoff").select_option("2026-08-17")
    expect(at("#cutoff-links a")).to_have_count(1)
    expect(at("#evidence-cutoff-source")).to_have_count(0)
    expect(at("#evidence-cutoff-quote")).to_have_text("")
    expect(slider).to_have_value("0")
    fits(page)
    expect(at("#rag-data tbody tr")).to_have_count(3)
    expect(at("#rag-data")).to_contain_text("11 / 12")
    expect(at("#event-proof")).to_contain_text("2025-01-20")
    expect(at("#event-proof")).to_contain_text("2026-11-07")
    expect(at("#event-data details")).to_have_count(4)
    at("#event-data summary").nth(1).press("Enter")
    expect(at("#event-data details").nth(1)).to_contain_text("R1 模型与海光 DCU")
    expect(at("#event-data a").nth(1)).to_have_attribute("href", "https://www.ithome.com/0/828/487.htm")
    fits(page)
    for before in ("2026-11-06", "2025-01-20"):
        at("#event-date").select_option(before)
        expect(at("#event-proof")).to_contain_text("还不能")
        expect(at("#event-data a")).to_have_count(0)
        expect(at("#event-case")).not_to_contain_text("海光")
        expect(at("#chat-as-of")).to_have_value("2026-10-12")
    at("#event-date").select_option("2026-11-07")
    expect(at("#event-data details")).to_have_count(4)
    expect(at("#event-proof")).to_contain_text("688041.SH")
    expect(at("#shadow-data")).to_contain_text("4.70%")
    at("#shadow-date").select_option("2026-11-19")
    expect(at("#shadow-proof")).to_contain_text("0 期已结算")
    expect(at("#shadow-data table")).to_have_count(0)
    at("#shadow-date").select_option("2026-11-20")
    expect(at("#shadow-proof")).to_contain_text("1 期已结算")
    expect(at("#shadow-data tbody tr")).to_have_count(3)
    fits(page)
    expect(at(".workbench-link")).to_have_attribute("href", "/chat")
    expect(at('.nav a[href="#agent"]')).to_have_count(1)
    at("#agent").evaluate("el => el.scrollIntoView({block: 'start'})")
    # Hold one old response across a failed date change. Neither the chart nor its
    # pressed state should still advertise the actual result from the previous date.
    actual = at('[data-compare="actual"]')
    assert not outcomes, outcomes
    actual.click()
    expect(at("#plot-title")).to_have_text("五日实际涨跌")
    held = []
    page.route("**/api/forecast/2026-10-19", lambda r: held.append(r), times=1)
    with page.expect_request("**/api/forecast/2026-10-19"):
        at("#folio-case").select_option("2026-10-19")
    page.route("**/api/stocks/business-context?as_of=2026-10-26*", lambda r: r.fulfill(status=503), times=1)
    at("#folio-case").select_option("2026-10-26")
    retry = at("#plotter .retry-read")
    expect(retry).to_be_visible()
    with page.expect_response("**/api/forecast/2026-10-19") as old:
        held[0].continue_()
    assert old.value.json()["as_of"] == "2026-10-19"
    expect(at("#source-path")).to_be_empty()
    expect(actual).to_have_attribute("aria-pressed", "false")
    expect(actual).to_have_text("揭晓实际")
    expect(at("#plot-note")).to_have_attribute("role", "status")
    expect(at("#plot-note")).to_contain_text("2026-10-26")
    expect(at("#plotter[aria-valuetext], #plotter[aria-label]")).to_have_count(0)
    retry.press("Enter")
    expect(at("#source-path")).to_contain_text("浪潮信息")
    expect(at("#folio-case")).to_have_value("2026-10-26")
    at("#folio-case").select_option("2026-10-12")
    expect(at("#source-path")).to_contain_text("寒武纪")
    expect(at("#backtest-result")).to_contain_text("未能加载")
    at("#backtest-result button").press("Enter")
    expect(at("#backtest-window")).to_be_enabled()
    expect(at("#backtest-result")).to_contain_text("37.66")
    fits(page)
    at("#plotter").press("Home")
    expect(at("#plotter")).to_have_attribute("aria-valuenow", "1")
    at("#plotter").press("End")
    at("#plotter").press("Escape")
    at("#chart-data summary").click()
    expect(at("#daily-data tbody tr")).to_have_count(6)
    fits(page)
    at("#chart-data summary").click()

    def inspect(tool):
        at("#tool-choice").select_option(tool)
        with page.expect_response("**/api/research/chat/inspect") as receipt:
            at("#chat-send").click()
        assert receipt.value.ok, (tool, receipt.value.status)
        expect(at("#chat-send")).to_be_visible()
        expect(at(".failure")).to_have_count(0)
        expect(at(".artifact").first).to_be_visible()
        fits(page)
        return receipt.value.json()

    for tool in ("business_graph", "market_history", "filing_metrics", "peer_financials",
                 "peer_evidence", "research_scope", "benchmark", "backtest"):
        inspect(tool)
        if tool == "market_history":
            at(".ink-legend button").first.click()
            expect(at(".ink-chart svg path[stroke]")).to_have_count(1)
            at(".ink-legend button").first.click()

    def compare_leaders(result):
        pair = result["data"]["rows"][:2]
        button = page.get_by_role("button", name="本地对比前两家五日曲线")
        with page.expect_response("**/api/research/chat/inspect") as comparison:
            button.press("Enter")
        assert comparison.value.request.post_data_json == {
            "as_of": result["as_of"], "tool": "compare_forecast",
            "arguments": {"stocks": [r["symbol"] for r in pair], "include_path": True},
        }
        chart = comparison.value.json()["artifacts"][0]
        assert chart["type"] == "line" and chart["as_of"] == result["as_of"]
        assert [s["name"] for s in chart["series"]] == [
            r["name"] + " · " + model for r in pair for model in ("图谱与量价", "仅量价")]
        assert all(len(s["values"]) == 5 for s in chart["series"])
        expect(at("#tool-folio .ink-chart svg path[stroke]")).to_have_count(4)
        expect(at("#tool-folio .folio-scroll")).to_be_focused()
        expect(at("#tool-choice")).to_have_value("screen_forecast")
        fits(page)

    at("#chat-clear").click()
    with page.expect_response("**/api/research/chat/inspect") as ranking_receipt:
        at('[data-chat-date="2026-10-12"]').click()
    ranking = ranking_receipt.value.json()
    assert [row["name"] for row in ranking["data"]["rows"]] == ["海光信息", "寒武纪", "瑞芯微"]
    expect(at("#tool-folio")).to_contain_text("图谱与量价")
    expect(at("#tool-folio")).to_contain_text("瑞芯微")
    compare_leaders(ranking)
    expect(at("#edit-args")).to_contain_text("AI 加速芯片")
    at("#edit-args").click()
    expect(at("#tool-business")).to_have_value("AI 加速芯片")
    at("#apply-settings").click()
    fits(page)
    at("#chat-clear").click()
    at("#edit-args").click()
    at("#tool-business").select_option("办公软件")
    at("#apply-settings").click()
    assert len(inspect("screen_forecast")["data"]["rows"]) == 1
    expect(at(".compare-leaders")).to_have_count(0)
    at("#chat-clear").click()
    fixture = inspect("compare_forecast")
    at("#edit-args").click()
    at("#tool-path").select_option("daily")
    at("#apply-settings").click()
    curve = inspect("compare_forecast")["artifacts"][0]
    assert curve["type"] == "line" and len(curve["series"]) == 4
    expect(at(".ink-chart svg path[stroke]")).to_have_count(4)
    at("#tool-folio .chart-data summary").first.click()
    expect(at("#tool-folio .chart-data tbody tr")).to_have_count(5)
    fits(page)
    at("#chat-clear").click()
    at("#tool-choice").select_option("market_history")
    at("#edit-args").click()
    at("#empty-stocks").click()
    expect(at("#apply-settings")).to_be_disabled()
    at("#stock-filter").fill("科大讯飞")
    at("#stock-options label").first.click()
    at("#tool-days").fill("40")
    at("#apply-settings").click()
    expect(at("#edit-args")).to_contain_text("科大讯飞")
    at("#baseline").check()
    expect(at("#edit-args")).to_contain_text("科大讯飞")
    inspect("market_history")
    at("#chat-clear").click()
    at("#tool-choice").select_option("filing_trend")
    at("#edit-args").click()
    at("#empty-stocks").click()
    for company in ("工业富联", "神州数码"):
        at("#stock-filter").fill(company)
        at("#stock-options label").first.click()
    at("#tool-period").select_option("2026-06-30")
    at("#apply-settings").click()
    trends = inspect("filing_trend")["artifacts"][0]["rows"]
    assert trends[0]["revenue_yoy_pct"] == 54.634988 and trends[1]["revenue_yoy_pct"] is None
    at("#chat-clear").click()
    at('[data-chat-date="2026-11-12"]').click()
    expect(at("#tool-folio")).to_contain_text("37.66")
    expect(at("#chat-as-of")).to_have_value("2026-11-12")
    fits(page)
    at("#chat-as-of").fill("2026-12-11")
    at("#chat-as-of").blur()
    assert inspect("event_path")["data"]["found"]
    assert inspect("shadow_signal")["data"]["rows"]
    assert inspect("shadow_review")["data"]["summary"]["scored"] == 16
    # Same name, different roles. Walk across a real disclosure boundary and confirm
    # official web citations render without falsely attributing them to a PDF page.
    at("#tool-choice").select_option("industry_evidence")
    at("#edit-args").click()
    at("#industry-query").fill("DeepSeek-R1")
    at("#apply-settings").click()
    for research_day, expected in (("2025-02-04", 1), ("2025-02-05", 2)):
        at("#chat-as-of").fill(research_day)
        at("#chat-as-of").dispatch_event("change")
        with page.expect_response(lambda response: response.url.endswith("/inspect")) as lookup:
            at("#chat-send").click()
        assert lookup.value.json()["data"]["total"] == expected
        expect(at("#tool-folio .source-book details")).to_have_count(expected)
        expect(at("#tool-folio .source-book")).not_to_contain_text("第 null 页")
        expect(at("#tool-folio .source-book a[href*='api-docs.deepseek.com']")).to_have_count(1)
        expect(at("#tool-folio .source-book a[href*='cloud.baidu.com']")).to_have_count(expected - 1)
        fits(page)
    at("#edit-args").click()
    at("#industry-query").fill("1.6T 光模块")
    at("#apply-settings").click()
    at("#chat-as-of").fill("2026-12-10")
    at("#chat-as-of").dispatch_event("change")
    with page.expect_response(lambda response: response.url.endswith("/inspect")) as lookup:
        at("#chat-send").click()
    assert lookup.value.json()["data"]["total"] == 4
    expect(at("#tool-folio .source-book details")).to_have_count(4)
    expect(at("#tool-folio .source-book a[href$='1225714602.PDF#page=14']")).to_have_count(1)
    expect(at("#tool-folio .source-book details").first).to_contain_text("公告 2026-12-09")
    expect(at("#tool-folio .source-book details").first).to_contain_text("自 2026-12-10 起可查")
    fits(page)
    at("#tool-choice").select_option("search_disclosure_pages")
    at("#edit-args").click()
    at("#disclosure-symbol").fill("300502.sz")
    at("#disclosure-query").fill("回购 股数 成交总金额")
    at("#disclosure-document").fill("1225678180.PDF")
    at("#apply-settings").click()
    for date, expected in (("2026-11-18", "no_visible_documents"), ("2026-11-19", "matched")):
        at("#chat-as-of").fill(date)
        at("#chat-as-of").dispatch_event("change")
        with page.expect_response(lambda response: response.url.endswith("/inspect")) as lookup:
            at("#chat-send").click()
        payload = lookup.value.json()
        indexed = os.environ.get("FINGRAPH_TEST_DISCLOSURE_PDFS")
        assert payload["data"]["status"] == (expected if indexed else "archive_unavailable")
        if indexed and expected == "matched":
            expect(at("#tool-folio")).to_contain_text("799,863,809.47")
            expect(at("#tool-folio .source-book a[href$='1225678180.PDF#page=2']")).to_have_count(1)
        else:
            assert not payload["evidence"]
            expect(at(".assistant").last).to_contain_text("暂无可查归档" if indexed else "未安装公告全文索引")
        fits(page)
    assert not requests and not unexpected, unexpected

    available = True
    page.goto(base + "/?date=2026-10-12#agent", wait_until="networkidle")
    ask = at("#chat-question")
    at('[data-chat-date="2026-10-12"]').click()
    assert ask.input_value().startswith("在 AI 加速芯片同行里")
    assert not requests
    at("[data-chat-question]").nth(1).click()
    expect(ask).to_have_value("样本里哪些公司已经披露了光模块业务？请列出同行和财报页码，区分整件产品、整件代工和只提供零部件的公司。没有证据的地方留空。")
    expect(at("#chat-as-of")).to_have_value("2026-08-24")
    at("[data-chat-question]").first.click()
    assert ask.input_value().startswith("寒武纪未来五天会涨吗？")
    expect(at("#chat-as-of")).to_have_value("2026-10-12")
    assert not requests
    ask.fill("比较这两家公司。")
    at("[data-chat-question]").first.click()
    expect(ask).to_have_value("比较这两家公司。")
    expect(at("#chat-as-of")).to_have_value("2026-10-12")
    ask.press("Shift+Enter")
    assert not requests
    ask.press("Enter")
    expect(at(".assistant")).to_have_count(1)
    expect(at(".assistant h3").first).to_be_focused()
    page.keyboard.press("Tab")
    expect(at(".research-answer .data-scroll")).to_be_focused()
    page.keyboard.press("Tab")
    expect(at(".research-tools summary").first).to_be_focused()
    expect(at(".research-answer table")).to_have_count(1)
    expect(at(".research-answer img,.research-answer a")).to_have_count(0)
    expect(at("#tool-folio .artifact")).to_have_count(len(fixture["artifacts"]))
    expect(at('#tool-folio a[href^="javascript:"], #tool-folio a[href*="unseen"]')).to_have_count(0)
    fits(page)
    ask.fill("把两家画成图。")
    ask.press("Enter")
    expect(at(".assistant")).to_have_count(2)
    assert len(requests[1]["messages"]) == 3
    assert requests[1]["research_context"]["as_of"] == "2026-10-12"
    failure = True
    ask.fill("重试演练")
    ask.press("Enter")
    expect(at(".failure")).to_have_count(1)
    expect(ask).to_have_value("重试演练")
    expect(at("#tool-folio")).to_contain_text("已查证部分")
    failure = False
    at(".retry-request").last.click()
    expect(at(".assistant")).to_have_count(4)
    assert len(requests[3]["messages"]) == 5
    # A rate-limited follow-up must not silently switch companies after an offline lookup.
    failure = 429
    ask.fill("画出刚才两家的曲线。")
    ask.press("Enter")
    expect(at(".failure").last).to_contain_text("限流")
    expect(at(".local-rescue")).to_have_count(0)
    at("#change-mode").click()
    at("#tool-choice").select_option("screen_forecast")
    at("#edit-args").click()
    at("#tool-business").select_option("服务器")
    at("#apply-settings").click()
    with page.expect_response("**/api/research/chat/inspect") as offline_lookup:
        at("#chat-send").click()
    assert offline_lookup.value.json()["research_context"] != requests[4]["research_context"]
    expect(at("#tool-folio")).to_contain_text("神州数码")
    evidence = at(".assistant").filter(has_text="神州数码").locator(".open-results")
    expect(evidence).to_be_visible()
    compare_leaders(offline_lookup.value.json())
    assert len(requests) == 5
    at("#change-mode").click()
    expect(ask).to_have_value("画出刚才两家的曲线。")
    failure = False
    at(".retry-request").last.click()
    expect(at("#chat-send")).to_be_visible()
    assert requests[5] == requests[4], (requests[4]["research_context"], requests[5]["research_context"])
    evidence.click()
    expect(at("#tool-folio")).to_contain_text("神州数码")
    at("#chat-as-of").fill("2026-08-24")
    at("#chat-as-of").dispatch_event("change")
    expect(at(".assistant")).to_have_count(0)
    fits(page)
    # A failed live example must not be confused with the different offline 01/02 presets.
    failure = 429
    at("#chat-clear").click()
    at("[data-chat-question]").first.click()
    at("#chat-as-of").fill("2026-10-19")
    at("#chat-as-of").blur()
    ask.press("Enter")
    expect(at(".failure")).to_contain_text("限流")
    expect(at(".local-rescue")).to_have_count(0)
    for index, date, tool, args in (
        (0, "2026-10-12", "compare_forecast", {"stocks": ["688256.SH"], "include_path": True}),
        (1, "2026-08-24", "peer_evidence", {"business": "光模块"}),
        (2, "2026-11-12", "backtest", {}),
        (3, "2026-10-12", "screen_forecast", {"business": "AI 加速芯片"}),
    ):
        at("#chat-clear").click()
        at("[data-chat-question]").nth(index).click()
        draft = ask.input_value()
        ask.press("Enter")
        expect(at(".failure")).to_contain_text("限流")
        expect(at(".failure h3")).to_be_focused()
        page.keyboard.press("Tab")
        expect(at(".local-rescue")).to_be_focused()
        count = len(requests)
        fits(page)
        with page.expect_response("**/api/research/chat/inspect") as local:
            page.keyboard.press("Enter")
        assert local.value.ok and local.value.request.post_data_json == {
            "as_of": date, "tool": tool, "arguments": args}
        expect(at(".assistant")).to_contain_text("离线查证")
        expect(at(".assistant h3")).to_be_focused()
        page.keyboard.press("Tab")
        expect(at(".assistant .research-tools summary")).to_be_focused()
        page.keyboard.press("Tab")
        expect(at(".assistant .compare-leaders,.assistant .open-results").first).to_be_focused()
        expect(at("#chat-send")).to_be_visible()
        if index == 0:
            expect(at(".assistant")).to_contain_text("寒武纪")
            expect(at(".assistant")).to_contain_text("图谱与量价 +0.58%")
            expect(at(".assistant")).to_contain_text("仅量价 +0.40%")
            expect(at("#tool-folio .ink-chart svg path[stroke]")).to_have_count(2)
        if index == 3:
            compare_leaders(local.value.json())
        expect(ask).to_have_value(draft)
        assert len(requests) == count
        at(".retry-request").click()
        expect(at(".failure")).to_have_count(2)
        assert requests[-1] == requests[-2]
        fits(page)
    assert outcomes == ["/api/forecast/2026-10-12/outcome"], outcomes
    assert not errors and not unexpected, (errors, unexpected)
    if out:
        out.mkdir(parents=True, exist_ok=True)
        page.goto(base + "/#agent", wait_until="networkidle")
        page.screenshot(path=out / f"fixture-chat-layout-{width}.png")
    page.close()
    print(f"OK {width}×{height}: archive, local tools, simulated model responses, retry, date boundary")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", choices=["chromium", "firefox", "msedge", "webkit"], default="chromium")
    parser.add_argument("--executable", help="custom browser executable if installed outside Playwright")
    parser.add_argument("--out", type=Path)
    opts = parser.parse_args()
    if urlsplit(opts.base).hostname not in ("127.0.0.1", "localhost", "::1"):
        parser.error("本检查只用于本机服务。")
    with sync_playwright() as pw:
        engine = pw.chromium if opts.browser == "msedge" else getattr(pw, opts.browser)
        browser = engine.launch(channel="msedge" if opts.browser == "msedge" else None,
                                executable_path=opts.executable)
        try:
            print(opts.browser, browser.version)
            for width, height in ((1440, 900), (390, 844), (320, 640)):
                check(browser, opts.base.rstrip("/"), width, height, opts.out)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
