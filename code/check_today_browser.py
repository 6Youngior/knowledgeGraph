"""Browser → normal /chat → actual Pi/GraphMCP, with loopback model and Bing fixtures.

Run with the project's Python and Playwright: python code/check_today_browser.py
Uses ephemeral loopback ports. Never targets a live provider or search daemon.
"""
import argparse
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from check_chat_trend import serve
from test_pi_today_search import ANSWER, BODY, DAY, FOLLOW, HISTORICAL, OUTBOUND, PATH, QUESTION, URL, loopback_services


def check(browser, base, daemon, model, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="zh-CN", service_workers="block")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def local_only(route):
        url = route.request.url
        if not url.startswith(base + "/") or (route.request.method == "POST" and url != base + PATH):
            errors.append(url)
            return route.abort()
        route.continue_()

    def send(question):
        get("#chat-question").fill(question)
        with page.expect_response(lambda r: r.url == base + PATH and r.request.method == "POST",
                                  timeout=70000) as result:
            get("#chat-send").click()
        response = result.value
        assert response.status == 200, (response.status, response.text()[:400])
        return response.request.post_data_json, response.json()

    page.route("**/*", local_only)
    get = page.locator
    page.goto(base + "/chat")
    expect(get("#chat-status")).to_have_attribute("data-mode", "live", timeout=15000)
    get("#chat-as-of").fill(HISTORICAL)
    historical_draft = "我的历史草稿不应迁移到今天"
    get("#chat-question").fill(historical_draft)
    get("#chat-mode").select_option("today")
    expect(get("#chat-question")).to_have_value("")
    expect(get("#today-notice")).to_contain_text("搜索仅发送公开关键词")
    expect(get("#today-search")).to_have_count(0)

    start = len(daemon.requests)
    outbound, first = send(QUESTION)
    assert {k: outbound[k] for k in BODY} == BODY
    assert first["session_id"] and first["as_of"] == DAY
    expect(get("#chat-transcript .assistant").last).to_contain_text(ANSWER)
    traces = get("#chat-transcript .research-tools")
    expect(traces.last).to_contain_text("公开搜索")
    source = get("#chat-transcript").get_by_role("link", name="本机测试线索", exact=False).first
    if not source.is_visible():
        traces.last.locator("summary").click()
    expect(source).to_have_attribute("href", URL)
    expect(source).to_have_attribute("rel", "noopener noreferrer")
    expect(get("#chat-transcript img[src*='example.org']")).to_have_count(0)
    assert daemon.requests[start:] == [OUTBOUND]
    assert "PRIVATE" not in str(daemon.requests)
    expect(get("#chat-form")).to_have_attribute("aria-busy", "false")

    daemon.fail = True
    try:
        outbound, resumed = send(FOLLOW)
    finally:
        daemon.fail = False
    assert outbound["session_id"] == first["session_id"] == resumed["session_id"]
    assert resumed["tool_details"][0]["status"] == "search_unavailable"
    expect(get("#chat-transcript .assistant").last).to_contain_text(ANSWER)
    expect(get("#chat-form")).to_have_attribute("aria-busy", "false")
    assert daemon.requests[start:] == [OUTBOUND, OUTBOUND]

    get("#chat-mode").select_option("research")
    expect(get("#chat-as-of")).to_have_value(HISTORICAL)
    expect(get("#chat-question")).to_have_value(historical_draft)
    assert not errors, errors
    page.close()
    print(f"PASS /chat {width}x{height}: one composer, private keyword boundary, citations, continuation and archive isolation")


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
            for dimensions in ((1440, 900), (390, 844), (320, 640)):
                check(browser, base, daemon, model, *dimensions)
            browser.close()


if __name__ == "__main__":
    main()
