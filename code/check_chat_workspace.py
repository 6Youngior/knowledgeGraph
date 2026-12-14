"""Exercise the browser → Pi HTTP contract with synthetic, local-only responses.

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
    live, fail, offline = False, False, True
    ceiling = "2026-12-13"
    api = "/api/research/pi-chat"
    session = "opaque-unit-session:1"
    fixture = {
        "as_of": DAY, "session_id": session, "research_context": {"as_of":DAY,"stocks":["300499.SZ"]},
        "tools": [{"name":"compare_forecast","ok":True}],
        "artifacts": [{"type":"line","title":"测试曲线","labels":["T+1","T+2"],"unit":"%",
                       "series":[{"name":name+" · "+method, "values":[1,2]}
                                 for name in ("甲","乙") for method in ("图谱与量价","仅量价")]}],
        "evidence": [{"title":"测试报告","page":5,"url":"https://static.cninfo.com.cn/test.pdf",
                      "available_at":"2026-01-01"}],
    }

    # These are loopback response fixtures, not pre-generated user answers.
    event={"id":"event:sample","kind":"技术","day":DAY,"available_at":DAY,"title":"测试发布",
           "url":"https://z.ai/blog/example","summary":"技术公告摘要"}
    chain={"title":"供应关系","url":"https://static.cninfo.com.cn/example.pdf",
           "available_at":DAY,"quote":"供货记录","page":12,"type":"SUPPLIES","source_name":"甲",
           "target_name":"乙","basis":"rank","confidence":"low"}
    test={"kind":"技术","id":"test:000000.SZ","available_at":DAY,"day":DAY,
          "url":"https://static.cninfo.com.cn/lab.PDF#page=8","summary":"原型试验"}
    fixture["evidence"].extend([event,chain,test,
        {**event,"url":"https://z.ai.evil.invalid/never"},
        {**event,"url":"https://z.ai/future","day":"2026-10-20","available_at":"2026-10-20"},
        {**event,"url":"https://z.ai/undated","available_at":None},
        {**chain,"url":"https://static.cninfo.com.cn/future.pdf","published_on":"2026-11-01"}])

    def intercept(route):
        req = route.request
        url = urlsplit(req.url)
        if url.netloc != urlsplit(base).netloc:
            external.append(req.url)
            return route.abort()
        if url.path.startswith("/api/") and url.path not in (api, api+"/status"):
            errors.append("Non-Pi request: "+url.path)
            return route.abort()
        if url.path == api+"/status":
            assert req.method=="GET"
            return route.fulfill(json={"available": live, "offline": offline,
                                       "reason":"离线模式" if offline else "Pi 未配置",
                                       "default_as_of":min("2026-12-11", ceiling),"ceiling":ceiling})
        if url.path == api:
            assert live and not offline and req.method=="POST"
            body = req.post_data_json
            model.append(body)
            if fail == "expired":
                return route.fulfill(status=409, json={"detail": "Pi 对话已结束。"})
            if fail == "interrupted":
                return route.fulfill(status=429, json={"detail": "模型请求过多。"}, headers={"X-Fin-Session": "ended"})
            if fail:
                return route.fulfill(status=429, json={"detail": "模拟模型限流。"})
            if body["question"]=="多家同行":
                many={"type":"line","title":"十二条线","as_of":DAY,"unit":"%",
                      "labels":["2026-01-02","2026-04-17","2026-10-19"],
                      "series":[{"name":f"同行{i//2} · "+("收盘价＋图谱" if i%2 else "仅收盘价"),
                                 "values":[None if i==0 else 0, -i, i]} for i in range(12)]}
                return route.fulfill(json={**fixture,"answer":"多家对照。", "answer_blocks":[
                    {"type":"markdown","text":"多家对照。"},
                    {"type":"artifact","artifact_index":0},
                    {"type":"artifact","artifact_index":1},
                ], "artifacts":[{**many,"as_of":"2099-01-01","title":"过期曲线"},many],
                   "research_context":{"as_of":DAY,"stocks":[f"00000{i}.SZ" for i in range(6)]}})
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
    page.goto(base + "/chat")
    expect(loc("#chat-setup")).to_be_visible()
    expect(loc("#chat-question")).to_be_editable()
    expect(loc("#chat-send")).to_be_disabled()
    loc("#chat-question").fill("留在输入框里的草稿")
    loc("#chat-question").press("Enter")
    loc("#chat-setup > summary").click()
    expect(loc("#setup-actions")).to_be_visible()
    expect(loc("#setup-reason")).to_have_text("离线模式")
    expect(loc("#setup-actions a")).to_have_attribute("href", "/#agent")
    expect(loc("[data-chat-question]").first).to_be_visible()
    expect(loc("#chat-question")).to_have_value("留在输入框里的草稿")
    expect(loc("#chat-transcript > article")).to_have_count(0)
    offline=False
    loc("#check-again").click()
    expect(loc("#setup-reason")).to_have_text("FinGraghAgent 未配置")
    expect(loc("#chat-form")).to_be_visible()
    assert not model
    fits()
    live=True
    loc("#check-again").click()
    expect(loc("#chat-status")).to_be_visible()
    expect(loc("#chat-status")).to_have_text("可发送")
    expect(loc("#chat-question")).to_have_value("留在输入框里的草稿")
    loc("#chat-question").fill("")
    if out:
        page.screenshot(path=str(out / f"compose-{width}.png"))
    loc("[data-chat-question]").first.click()
    expect(loc("#chat-as-of")).to_have_value("2026-12-11")
    expect(loc("#chat-as-of")).to_have_attribute("max", "2026-12-13")
    expect(loc("#chat-question")).to_have_value(re.compile("寒武纪"))
    assert not model
    loc("#chat-mode").select_option("research")
    loc("#chat-as-of").fill(DAY)
    loc("#chat-question").fill("比较两家公司")
    loc("#chat-question").press("Enter")
    answer = loc(".markdown-answer")
    expect(answer).to_be_visible()
    expect(loc("#tool-folio")).to_be_hidden()
    expect(loc(".research-turn .artifact, .research-turn .source-book")).to_have_count(0)
    expect(loc(".research-tools")).to_contain_text("预测对照")
    expect(loc(".research-tools")).not_to_contain_text("compare_forecast")
    loc(".open-results").click()
    expect(loc("#tool-folio .ink-chart svg path[stroke]")).to_have_count(4)
    refs=loc("#tool-folio .report-ref")
    expect(refs).to_have_count(4)
    expect(refs.nth(1).locator("a")).to_have_attribute("href",event["url"])
    expect(refs.nth(1)).to_contain_text("摘要：技术公告摘要")
    expect(refs.nth(1).locator("blockquote")).to_have_count(0)
    expect(refs.nth(2)).to_contain_text("供需：甲 → 乙")
    expect(refs.nth(2)).to_contain_text("置信度低")
    expect(refs.nth(3).locator("a")).to_have_attribute("href",test["url"])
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
    assert model == [
        {"as_of":DAY,"question":"比较两家公司"},
        {"as_of":DAY,"question":"画出两家公司逐日预测曲线","session_id":session},
    ], model
    loc("#chat-history").click()
    expect(loc("#turn-list li")).to_have_count(2)
    loc("#turn-list li button").first.click()
    expect(loc("#to-latest")).to_be_visible()
    loc("#to-latest").click()
    expect(loc("#chat-question")).to_be_focused()
    fits()
    loc("#chat-question").fill("多家同行")
    loc("#chat-send").click()
    answer=loc(".assistant").last
    expect(answer.locator(".artifact")).to_have_count(1)
    expect(answer.locator("figcaption")).to_contain_text("十二条线")
    expect(answer).not_to_contain_text("过期曲线")
    expect(loc("#chat-context")).to_contain_text("等 6 家")
    expect(answer.locator(".ink-chart svg path[stroke]")).to_have_count(12)
    colors=answer.locator(".ink-chart svg path[stroke]").evaluate_all(
        "lines=>lines.map(line=>getComputedStyle(line).stroke)")
    keys=answer.locator(".ink-legend i").evaluate_all(
        "marks=>marks.map(mark=>getComputedStyle(mark).borderTopColor)")
    assert len(set(colors))==12 and colors==keys, (colors,keys)
    answer.locator(".ink-chart").press("Home")
    expect(answer.locator(".ink-value").first).to_have_text("缺失")
    fits()
    loc("#chat-as-of").fill("2026-10-12")
    expect(loc("#chat-transcript > article")).to_have_count(0)
    expect(loc("#tool-folio")).to_be_hidden()
    expect(loc("#chat-feedback")).to_contain_text("已开启新研究日")
    fail=True
    loc("#chat-question").fill("只看该日")
    loc("#chat-send").click()
    expect(loc(".turn-warning")).to_have_text("模拟模型限流。")
    expect(loc("#chat-question")).to_have_value("只看该日")
    assert model[-1] == {"as_of":"2026-10-12","question":"只看该日"}
    fail=False
    loc(".retry-request").click()
    expect(loc(".research-turn.assistant")).to_have_count(1)
    loc("#chat-clear").click()
    loc("#chat-question").fill("新的问题")
    loc("#chat-send").click()
    expect(loc(".research-turn.assistant")).to_have_count(1)
    assert model[-1] == {"as_of":"2026-10-12","question":"新的问题"}
    # The gate (429) preserves the session. A forgotten or expired session
    # requires an explicit retry without the old handle, even on the same day.
    for error in (True, "expired", "interrupted"):
        fail=error
        question="比较过去和现在的同行"
        loc("#chat-question").fill(question)
        loc("#chat-send").click()
        expect(loc(".retry-request")).to_be_visible()
        assert model[-1].get("session_id") == session
        if error is True:
            expect(loc(".retry-request")).to_have_text("重试原问题")
        else:
            expect(loc(".retry-request")).to_have_text("用新对话重试")
            expect(loc("#chat-context")).to_contain_text("不含上文")
        expect(loc(".failure").last).not_to_contain_text("Pi")
        fail=False
        loc(".retry-request").click()
        expect(loc("#chat-stop")).to_be_hidden()
        assert model[-1].get("session_id") == (session if error is True else None)
        assert model[-1]["question"] == question
        fits()

    def reopen_current():
        loc("#saved-chat-list").click()
        loc('.history-open[aria-current="true"]').click()
        expect(loc("#chat-history-dialog")).to_be_hidden()

    # An ended handle must not be resurrected by restoring its transcript.
    # Busy before a turn (429 without the header) is the exception.
    for error in (True, "expired", "interrupted"):
        fail=error
        loc("#chat-question").fill("重开会话检查")
        loc("#chat-send").click()
        expect(loc(".retry-request")).to_be_visible()
        assert model[-1].get("session_id") == session
        fail=False
        reopen_current()
        expect(loc("#chat-question")).to_have_value("重开会话检查")
        expect(loc("#chat-feedback")).to_contain_text("可以继续追问" if error is True else "请写明研究对象")
        loc("#chat-send").click()
        expect(loc("#chat-stop")).to_be_hidden()
        assert model[-1].get("session_id") == (session if error is True else None)

    # A second draft is never replaced by the failed message or auto-submitted.
    page.evaluate("""() => {
      const actual=window.fetch;
      window.fetch=(url,opts)=>{
        window.fetch=actual;
        return new Promise(resolve=>{ window.failDraft=()=>resolve(
          new Response(JSON.stringify({detail:"请稍后重试。"}), {status:429})); });
      };
    }""")
    loc("#chat-question").fill("原问题")
    loc("#chat-send").click()
    expect(loc("#chat-stop")).to_be_visible()
    loc("#chat-question").fill("尚未发送的下一问")
    page.evaluate("window.failDraft()")
    expect(loc(".retry-request")).to_be_visible()
    sent=len(model)
    loc(".retry-request").click()
    expect(loc("#chat-question")).to_have_value("尚未发送的下一问")
    assert len(model)==sent
    # Emulate a late transport that ignores abort. Restarting on the same date
    # must drop the stale answer and cannot interrupt the next session.
    page.evaluate("""() => {
      const actual=window.fetch;
      window.fetch=(url,opts)=>{
        window.fetch=actual;
        return new Promise(resolve=>{ window.releaseLate=()=>resolve(new Response(
          JSON.stringify({as_of:"2026-10-12",session_id:"stale",answer:"过期回答"}))); });
      };
    }""")
    loc("#chat-question").fill("稍后才返回")
    loc("#chat-send").click()
    expect(loc("#chat-stop")).to_be_visible()
    loc("#chat-clear").click()
    page.evaluate("window.releaseLate()")
    loc("#saved-chat-list").click()
    loc(".history-open").first.click()
    expect(loc("#chat-feedback")).to_contain_text("请写明研究对象")
    loc("#chat-clear").click()
    loc("#chat-question").fill("全新会话")
    loc("#chat-send").click()
    expect(loc(".research-turn.assistant")).to_have_count(1)
    expect(loc("#chat-transcript")).not_to_contain_text("过期回答")
    assert model[-1] == {"as_of":"2026-10-12","question":"全新会话"}
    loc("#chat-question").fill("已经保存的追问草稿")
    # A newly pinned server must not list, search, restore or export later
    # records. Narrowing the ceiling must not destroy them either.
    ceiling="2026-10-11"
    page.reload()
    loc("#saved-chat-list").click()
    expect(loc("#chat-history-status")).to_contain_text("已保存 0 个会话")
    loc("#chat-history-search").fill("全新会话")
    expect(loc("#chat-history-status")).to_contain_text("匹配 0 个")
    expect(loc(".history-open, .history-report")).to_have_count(0)
    loc("#close-chat-history").click()
    ceiling="2026-10-12"
    page.reload()
    loc("#saved-chat-list").click()
    expect(loc(".history-open").first).to_be_visible()
    expect(loc("#chat-history-list")).not_to_contain_text(DAY)
    loc("#chat-history-search").fill("全新会话")
    expect(loc(".history-open")).to_have_count(1)
    loc(".history-open").click()
    expect(loc("#chat-as-of")).to_have_value("2026-10-12")
    expect(loc("#chat-question")).to_have_value("已经保存的追问草稿")
    expect(loc(".research-turn.assistant")).to_have_count(1)
    loc("#chat-send").click()
    expect(loc("#chat-stop")).to_be_hidden()
    assert model[-1] == {"as_of":"2026-10-12","question":"已经保存的追问草稿"}
    assert not external and not errors, (external,errors)
    page.close()
    print(f"{width}×{height}: Pi only, session reset, late response, optional chart/source, Markdown, cutoff, error recovery passed")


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
