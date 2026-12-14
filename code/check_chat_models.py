"""Local-only model/date composer checks; see check_chat_workspace.py for server setup."""
from argparse import ArgumentParser
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

MODELS = {"a"*20: "deepseek-v4.1-flash", "b"*20: "provider/another-tool-calling-model"}
DAY = "2026-12-11"
API = "/api/research/pi-chat"


def check(browser, base, width, height, out):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN", service_workers="block")
    page.set_default_timeout(5000)
    failures, calls = [], []
    page.on("pageerror", lambda exc: failures.append(str(exc)))
    get = page.locator

    def local(route):
        request = route.request
        if request.url == base + API + "/status":
            return route.fulfill(json={"available": True, "ceiling": "2026-12-13", "default_as_of": DAY,
                                      "models": [{"selector": k, "label": v} for k, v in MODELS.items()]})
        if request.url == base + API:
            body = request.post_data_json
            calls.append(body)
            return route.fulfill(json={"as_of": body["as_of"], "model_selector": body["model_selector"],
                                       "model_label": MODELS[body["model_selector"]], "mode": body["mode"],
                                       "session_id": body.get("session_id", str(len(calls)).zfill(32)),
                                       "answer": "对话测试。\n\n" * 24})
        if request.method != "GET" or not request.url.startswith(base + "/"):
            failures.append(request.url)
            return route.abort()
        route.continue_()

    page.route("**/*", local)
    page.add_init_script("""(() => {
      const fetch = window.fetch;
      window.fetch = async (url, opts) => {
        if (url.endsWith('/status')) await new Promise(resolve => window.ready = resolve);
        if (opts?.method === "POST") await new Promise(resolve => window.reply = resolve);
        return fetch(url, opts);
      };
    })()""")
    page.goto(base + "/chat")
    model, mode, day = get("#chat-model"), get("#chat-mode"), get("#chat-as-of")
    draft, send = get("#chat-question"), get("#chat-send")
    draft.fill("启动时输入的草稿")
    page.evaluate("window.ready()")
    expect(send).to_be_enabled()
    expect(draft).to_have_value("启动时输入的草稿")
    expect(model).to_have_value("a"*20)
    expect(mode).to_have_value("latest")
    expect(day).to_have_value(DAY)
    expect(day).to_be_hidden()
    expect(get("#archive-day")).to_have_text(DAY)
    if out:
        draft.fill("")
        page.screenshot(path=out / f"model-{width}.png")
        draft.fill("启动时输入的草稿")
    model.select_option("b"*20)
    expect(draft).to_have_value("启动时输入的草稿")
    send.click()
    for item in (model, mode, day):
        expect(item).to_be_disabled()
    draft.fill("还要继续追问")
    page.evaluate("window.reply()")
    expect(send).to_be_enabled()
    expect(draft).to_be_focused()
    expect(get(".assistant h3")).to_be_in_viewport()
    assert calls == [{"as_of": DAY, "mode": "latest", "model_selector": "b"*20, "question": "启动时输入的草稿"}]
    mode.select_option("research")
    expect(get("#chat-transcript")).to_be_empty()
    day.fill("2026-08-25")
    expect(day).to_be_visible()
    expect(get("#archive-day")).to_be_hidden()
    if out:
        page.screenshot(path=out / f"research-{width}.png")
    draft.fill("历史问题")
    send.click()
    page.evaluate("window.reply()")
    expect(get("#chat-stop")).to_be_hidden()
    assert calls[-1] == {"as_of": "2026-08-25", "mode": "research", "question": "历史问题", "model_selector": "b"*20}
    model.select_option("a"*20)
    expect(get("#chat-transcript")).to_be_empty()
    mode.select_option("latest")
    expect(day).to_have_value(DAY)
    get("#saved-chat-list").click()
    entry = get(".history-open").filter(has_text="启动时输入的草稿")
    expect(entry).to_contain_text(MODELS["b"*20])
    entry.click()
    expect(model).to_have_value("b"*20)
    expect(mode).to_have_value("latest")
    expect(draft).to_have_value("还要继续追问")
    send.click()
    page.wait_for_function("document.getElementById('to-latest').hidden === true")
    page.evaluate("document.getElementById('chat-viewport').scrollTop=0")
    page.wait_for_function("document.getElementById('to-latest').hidden === false")
    page.evaluate("window.reply()")
    expect(get("#chat-stop")).to_be_hidden()
    assert calls[-1]["session_id"] == "1".zfill(32)
    assert page.evaluate("document.getElementById('chat-viewport').scrollTop") == 0
    assert page.evaluate("""() => [...document.querySelectorAll(
        'html, #chat-form, .research-submit, .workspace-header, .composer-date'
    )].every(n=>n.scrollWidth<=n.clientWidth+1)""")
    assert not failures, failures
    page.close()
    print(f"{width}×{height}: startup draft, model switch, pinned dates, history, focus and scroll passed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", choices=["chromium", "firefox"], default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("仅连接本机服务。")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        app = getattr(pw, args.browser).launch(executable_path=args.executable, headless=True)
        for size in [(1440, 900), (768, 1024), (390, 844), (320, 640)]:
            check(app, args.base.rstrip("/"), *size, args.out)
        app.close()
