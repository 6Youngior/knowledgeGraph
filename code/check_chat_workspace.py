"""Check /chat against an offline local service, with model responses intercepted.

    FINGRAPH_OFFLINE=1 python code/app.py
    python code/check_chat_workspace.py --browser chromium
    python code/check_chat_workspace.py --browser firefox
"""
import argparse
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


DAY = "2026-10-19"
MARKDOWN = """## 核查结论

**两种预测**与 *披露出处* 分开看。 [公告原页](https://static.cninfo.com.cn/test.pdf#page=5)

- 第一项
  - 子项

| 时间 | 证据 |
| --- | --- |
| 当日 | 已公开 |

```python
print("<stock>")
```

![本地图](/static/img/forecast-workbench.png)
![站外图](https://example.org/never-fetch.png)

<a href="https://example.net/"><img src="https://example.org/raw.png"></a>
[无效链接](javascript:alert%281%29)
"""


def check(browser, base, width, height, out=None):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN",
                            reduced_motion="reduce", service_workers="block")
    page.set_default_timeout(12000)
    errors, external, model = [], [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    loc = page.locator
    mobile = width <= 1050
    live, fail, fixture = False, False, {}

    def intercept(route):
        req = route.request
        url = urlsplit(req.url)
        if url.netloc != urlsplit(base).netloc:
            external.append(req.url)
            return route.abort()
        assert urlsplit(page.url).path!="/chat" or not url.path.endswith("/inspect"), "Agent page attempted an offline lookup"
        if live and url.path == "/api/research/chat/status":
            return route.fulfill(json={"available": True})
        if url.path == "/api/research/chat" and req.method == "POST":
            assert live, "Offline mode attempted a model call"
            body = req.post_data_json
            model.append(body)
            if fail:
                return route.fulfill(status=429, json={"detail": "模拟模型限流。"})
            if len(model)==2:
                chart=next(i for i,a in enumerate(fixture["artifacts"]) if a["type"]=="line")
                return route.fulfill(json={**fixture,"answer":"按日比较。注意预测误差。", "answer_blocks":[
                    {"type":"markdown","text":"按日比较。"},
                    {"type":"artifact","artifact_index":chart},
                    {"type":"markdown","text":"注意**预测误差**。"},
                    {"type":"source","evidence_index":0},
                ]})
            return route.fulfill(json={**fixture, "as_of": body["as_of"], "answer": MARKDOWN})
        return route.continue_()

    def fits():
        if loc("#chat-form").is_visible() and not loc("#tool-folio").is_visible():
            box = loc("#chat-form").bounding_box()
            assert box["y"] >= 0 and box["y"]+box["height"] <= height+1, box
        assert page.evaluate("""() => [...document.querySelectorAll(
            'html, .desk-thread, .workspace-compose, .research-turn, .tool-folio, .folio-scroll'
        )].filter(n => n.clientWidth && n.scrollWidth > n.clientWidth+2)
        .map(n => [n.id || n.className, n.scrollWidth, n.clientWidth])""") == []

    def close_folio():
        if mobile:
            assert loc("#tool-folio").get_attribute("aria-modal") == "true"
            page.keyboard.press("Escape")
        else:
            loc("#tool-folio .back-to-case").click()
        expect(loc("#tool-folio")).to_be_hidden()

    page.route("**/*", intercept)
    page.goto(base + "/")
    expect(loc(".workbench-link")).to_have_attribute("href", "/chat")
    loc(".workbench-link").click()
    page.wait_for_url(base + "/chat")
    expect(loc("#setup-actions")).to_be_visible()
    expect(loc("#setup-actions a")).to_have_attribute("href", "/#agent")
    expect(loc("#chat-question")).to_be_hidden()
    expect(loc("[data-chat-question]").first).to_be_hidden()
    expect(loc("#chat-transcript > article")).to_have_count(0)
    assert not model
    fits()
    # Prepare typed tool data outside the browser; /chat itself must never
    # issue a local lookup. Use incidental charts and citations to test isolation.
    archive=page.request.post(base+"/api/research/chat/inspect", data={
        "as_of": DAY, "tool": "compare_forecast",
        "arguments": {"stocks":["300499.SZ","603019.SH"],"include_path":True},
    })
    assert archive.ok
    fixture=archive.json()

    # Same route, controlled response, real interaction and date-bounded context.
    live=True
    loc("#check-again").click()
    expect(loc("#chat-status")).to_have_text("模型对话")
    if out:
        page.screenshot(path=str(out / f"compose-{width}.png"))
    loc("[data-chat-question]").first.click()
    expect(loc("#chat-question")).to_have_value(re.compile("寒武纪"))
    assert not model
    loc("#chat-as-of").fill(DAY)
    loc("#chat-question").fill("比较两家公司")
    loc("#chat-question").press("Enter")
    answer = loc(".markdown-answer")
    expect(answer).to_be_visible()
    expect(loc("#tool-folio")).to_be_hidden()
    expect(loc(".research-turn .artifact, .research-turn .source-book")).to_have_count(0)
    expect(loc(".research-tools")).to_contain_text("compare_forecast")
    loc(".open-results").click()
    expect(loc("#tool-folio .ink-chart svg path[stroke]")).to_have_count(4)
    assert loc("#tool-folio a[href*='#page=']").count() > 0
    loc(".paired-legend button").first.click()
    expect(loc("#tool-folio .ink-chart svg path[stroke]")).to_have_count(3)
    fits()
    close_folio()
    expect(loc(".open-results")).to_be_focused()
    expect(answer.locator("h2")).to_have_text("核查结论")
    expect(answer.locator("ul ul li")).to_have_text("子项")
    expect(answer.locator("table tbody tr")).to_contain_text("已公开")
    expect(answer.locator("pre code")).to_have_text('print("<stock>")')
    expect(answer.locator(".markdown-codebar")).to_contain_text("python")
    expect(answer.locator("img")).to_have_count(1)
    answer.locator("img").scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('.markdown-answer img').naturalWidth > 0")
    raw = answer.locator("a").evaluate_all("(links) => links.map(a => [a.href,a.target,a.rel])")
    assert raw == [
        ["https://static.cninfo.com.cn/test.pdf#page=5", "_blank", "noopener noreferrer"],
        ["https://example.org/never-fetch.png", "_blank", "noopener noreferrer"],
    ], raw
    fits()
    if out:
        answer.locator("h2").scroll_into_view_if_needed()
        page.screenshot(path=str(out / f"reply-{width}.png"))

    loc("#chat-question").fill("画出两家公司逐日预测曲线")
    loc("#chat-send").click()
    expect(loc(".agent-answer .ink-chart svg path[stroke]")).to_have_count(4)
    expect(loc(".agent-answer .artifact")).to_have_count(1)
    expect(loc(".agent-answer .answer-source")).to_have_attribute("href",re.compile("#page="))
    expect(loc(".agent-answer .source-book")).to_have_count(0)
    expect(loc(".agent-answer .artifact + .markdown-answer strong")).to_have_text("预测误差")
    expect(loc("#tool-folio")).to_be_hidden()
    assert model[-1]["as_of"] == DAY and [m["role"] for m in model[-1]["messages"]] == [
        "user", "assistant", "user"]
    assert model[-1]["research_context"] == fixture["research_context"]
    loc("#chat-history").click()
    expect(loc("#turn-list li")).to_have_count(2)
    loc("#turn-list li button").first.click()
    expect(loc("#to-latest")).to_be_visible()
    loc("#to-latest").click()
    expect(loc("#chat-question")).to_be_focused()
    fits()
    loc("#chat-as-of").fill("2026-10-12")
    expect(loc("#chat-transcript > article")).to_have_count(0)
    expect(loc("#tool-folio")).to_be_hidden()
    expect(loc("#chat-feedback")).to_contain_text("已清空")
    fail=True
    loc("#chat-question").fill("只看该日")
    loc("#chat-send").click()
    expect(loc(".turn-warning")).to_have_text("模拟模型限流。")
    expect(loc("#chat-question")).to_have_value("只看该日")
    assert model[-1] == {"as_of":"2026-10-12","messages":[{"role":"user","content":"只看该日"}]}
    assert not external and not errors, (external,errors)
    page.close()
    print(f"{width}×{height}: setup, model-only chat, optional chart/source, Markdown, cutoff, error recovery passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", choices=["chromium","firefox"], default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("本检查只用于本机服务。")
    args.base = args.base.rstrip("/")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = getattr(playwright,args.browser).launch(executable_path=args.executable,headless=True)
        for viewport in [(1440,900),(768,1024),(390,844),(320,640)]:
            check(browser,args.base,*viewport,args.out)
        browser.close()


if __name__ == "__main__":
    main()
