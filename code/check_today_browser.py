"""Exercise /chat → disposable Pi RPC → GraphMCP. Model and Bing daemon are loopback fixtures.

Requires a free loopback port 3210, Pi dependencies and Playwright Chromium:
    python code/check_today_browser.py [--executable PATH]
"""
import argparse
import os
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from check_chat_trend import serve
from test_pi_today_search import BODY, PATH, TERMS, loopback_services


def check(browser, base, daemon, model, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN", service_workers="block")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def local_only(route):
        url = route.request.url
        if not url.startswith(base + "/") or (route.request.method == "POST" and url != base + PATH + "/today"):
            errors.append(url)
            return route.abort()
        route.continue_()

    page.route("**/*", local_only)
    get = page.locator
    page.goto(base + "/chat")
    expect(get("#chat-today")).to_be_visible(timeout=15000)
    draft = "我的历史问题不能出现在检索请求里。"
    get("#chat-mode").select_option("research")
    get("#chat-as-of").fill("2026-01-05")
    get("#chat-question").fill(draft)
    get("#chat-today").click()
    expect(get("#today-send")).to_be_disabled()
    before = len(daemon.requests)
    get("#today-query").fill("寒武纪 private")
    with page.expect_response(base + PATH + "/today") as invalid:
        get("#today-send").click()
    assert invalid.value.status == 422
    assert len(daemon.requests) == before and len(model.requests) == before * 2
    get("#today-query").fill(TERMS)
    expect(get("#today-preview")).to_contain_text(TERMS)
    with page.expect_response(base + PATH + "/today", timeout=60000) as finished:
        get("#today-send").click()
    response = finished.value
    assert response.status == 200, (response.status, response.text()[:200])
    assert response.request.post_data_json == BODY
    assert len(daemon.requests) == before + 1 and len(model.requests) == (before + 1) * 2
    assert draft not in str(model.requests)
    expect(get("#today-results a")).to_have_attribute("href", "https://example.org/source")
    expect(get("#today-results a")).to_have_attribute("rel", "noopener noreferrer")
    expect(get("#today-results img")).to_have_count(0)
    expect(get("#today-results time")).to_contain_text("检索")
    expect(get("#today-results")).to_contain_text("<img src=")
    expect(get("#today-results")).to_contain_text("只收到本机检索线索。")
    assert page.evaluate("""() => [...document.querySelectorAll(
        'html, #today-search, #today-results')].every(e => e.scrollWidth <= e.clientWidth + 1)""")
    page.keyboard.press("Escape")
    expect(get("#today-search")).to_be_hidden()
    expect(get("#today-results")).to_be_empty()
    expect(get("#chat-question")).to_have_value(draft)
    expect(get("#chat-as-of")).to_have_value("2026-01-05")
    expect(get("#chat-transcript")).to_be_empty()
    with patch.dict(os.environ, FINGRAPH_WEB_SEARCH="off"):
        page.reload()
        expect(get("#chat-status")).to_have_attribute("data-mode", "live")
        expect(get("#chat-today")).to_be_hidden()
    assert not errors, errors
    page.close()
    print(f"PASS /chat {width}×{height}: opt-in, exact keyword, text-only snippets, isolated draft and date")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled.")
    with loopback_services() as (daemon, model):
        with patch("dotenv.load_dotenv", return_value=False):
            from app import app
        with serve(app) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=args.executable)
            for size in ((1440, 900), (390, 844), (320, 640)):
                check(browser, base, daemon, model, *size)
            browser.close()


if __name__ == "__main__":
    main()
