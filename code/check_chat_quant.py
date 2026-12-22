"""Exercise / → /chat → real graph/forecast/backtest tools, without a hosted model.

Run python code/check_chat_quant.py after installing Pi, MCP and Playwright.
The upstream LLM is scripted. All chart values and citations come from the
project tools. Optional --out screenshots are test evidence, not provider runs.
"""
import argparse
import os
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from check_chat_trend import serve
from test_pi_quant_flow import DAY, ScriptedModel


def check(browser, base, model, size, out):
    width, height = size
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN",
                            reduced_motion="reduce", service_workers="block")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def local_only(route):
        url = route.request.url
        # The homepage reads the archive; the independent conversation must
        # only use the Agent endpoint, never the homepage inspection route.
        from_chat = route.request.frame.url.startswith(base + "/chat")
        if not url.startswith(base + "/") or (from_chat and "/api/research/chat" in url):
            errors.append(url)
            return route.abort()
        route.continue_()

    page.route("**/*", local_only)
    page.goto(base + "/")
    page.locator('a[href="/chat"]:visible').first.click()
    page.wait_for_url(base + "/chat")
    get = page.locator
    expect(get("#chat-status")).to_have_attribute("data-mode", "live")
    expect(get("#chat-as-of")).to_have_value(DAY)
    get("[data-chat-question]").nth(2).click()
    assert "新易盛" in get("#chat-question").input_value()
    assert not model.calls

    def ask(prompt, names, n, session=None):
        if prompt:
            get("#chat-question").fill(prompt)
        with page.expect_response(base + "/api/research/pi-chat", timeout=90000) as event:
            get("#chat-send").click()
        res = event.value
        assert res.ok, (res.status, res.text()[:200])
        assert res.request.post_data_json.get("session_id") == session
        body = res.json()
        assert body["engine"] == "pi" and body["as_of"] == DAY
        assert not session or body["session_id"] == session
        assert body["tools"] == [{"name": name, "ok": True} for name in names]
        artifact = body["artifacts"][body["answer_blocks"][-1]["artifact_index"]]
        assert len(artifact["labels"]) == n
        answer = get(".assistant").last
        expect(answer.locator(".artifact")).to_have_count(1)
        expect(answer.locator(".research-tools")).not_to_contain_text("Pi")
        expect(answer.locator(".research-tools")).not_to_contain_text(names[-1])
        visual = answer.locator(".ink-chart")
        expect(visual.locator("svg path[stroke]")).to_have_count(len(artifact["series"]))
        expect(answer.locator(".ink-cursor")).to_have_text(artifact["labels"][-1])
        labels = visual.locator(".axis-label").evaluate_all(
            "nodes=>nodes.map(n=>[n.getBoundingClientRect().left,n.getBoundingClientRect().right])")
        assert len(labels) >= 2 and all(a[1]+6 <= b[0] for a, b in zip(labels, labels[1:])), labels
        assert page.evaluate("""() => [...document.querySelectorAll(
            'html,.workspace-header,.research-turn,.ink-readout,.ink-chart,#chat-form'
        )].every(n=>n.scrollWidth<=n.clientWidth+1)""")
        if out:
            page.screenshot(path=str(out / f"loopback-{names[-1]}-{width}-{len(model.calls)}.png"))
        answer.locator(".chart-data summary").click()
        rows = answer.locator(".chart-data tbody tr").evaluate_all(
            "rows=>rows.map(r=>[r.cells[0].innerText,...[...r.cells].slice(1).map(c=>Number(c.innerText))])")
        assert rows == [[label, *(s["values"][i] for s in artifact["series"])]
                        for i, label in enumerate(artifact["labels"])]
        answer.locator(".chart-data summary").click()
        return body["session_id"], {s["name"].split(" · ")[-1]: s["values"] for s in artifact["series"]}

    session, first = ask(None, ["business_peers", "live_forecast"], 5)
    expect(get(".paired-legend")).to_contain_text("仅收盘价")
    expect(get(".paired-legend")).to_contain_text("收盘价＋图谱")
    expect(get(".paired-legend")).not_to_contain_text("量价")
    get(".open-results").click()
    expect(get("#tool-folio .source-book a").first).to_be_visible()
    get("#tool-folio .back-to-case").click()

    _, second = ask("只保留新易盛，再算一次并画图。", ["live_forecast"], 5, session)
    assert first["仅收盘价"] == second["仅收盘价"]
    assert first["收盘价＋图谱"] != second["收盘价＋图谱"]
    _, returns = ask("用寒武纪和海光信息回测过去60个交易日，每五日选一只，单边10个基点。请画图。",
                     ["live_backtest"], 13, session)
    assert set(returns) == {"收盘价＋图谱", "仅收盘价", "同池等权"}
    assert len(model.calls) == 7
    assert not errors, errors
    page.close()
    print(f"PASS {width}×{height}: loopback model, real peer lookup → 2 forecasts → 3 backtest curves")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=["chromium", "firefox"], default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled.")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), ScriptedModel) as model:
        threading.Thread(target=model.serve_forever, daemon=True).start()
        os.environ.update(LLM_BASE_URL=f"http://127.0.0.1:{model.server_port}/v1", LLM_API_KEY="loopback-only",
                          LLM_MODEL="local-test", LLM_PROVIDER="openai-compatible", FINGRAPH_WEB_CHAT="1",
                          FINGRAPH_PI_USAGE_DB=str(Path(tmp) / "test.sqlite"), FINGRAPH_AS_OF=DAY,
                          FINGRAPH_OFFLINE="0", FINGRAPH_CHAT_TEST_TOKEN_LIMIT="1000000")
        with patch("dotenv.load_dotenv", return_value=False):
            from app import app
        try:
            with serve(app) as base, sync_playwright() as pw:
                browser = getattr(pw, args.browser).launch(executable_path=args.executable)
                for size in ((1440, 900), (1280, 720), (390, 844), (320, 640)):
                    # This model omits usage receipts. Keep conservative reservations
                    # in each isolated browser's own temporary test ledger.
                    os.environ["FINGRAPH_PI_USAGE_DB"] = str(Path(tmp) / f"test-{size[0]}.sqlite")
                    model.calls = []
                    check(browser, base, model, size, args.out)
                browser.close()
        finally:
            model.shutdown()


if __name__ == "__main__":
    main()
