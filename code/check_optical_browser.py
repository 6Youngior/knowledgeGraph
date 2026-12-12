"""Optional Playwright check of the local homepage. Use FINGRAPH_AS_OF=2026-11-12."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect


def check(browser, base, width, out):
    page = browser.new_page(viewport={"width": width, "height": 960}, reduced_motion="reduce")
    page.set_default_timeout(10000)
    errors, requests = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: requests.append(r.url) if r.url.endswith("/outcome") else None)
    page.goto(base + "/#optical-events", wait_until="networkidle")
    loc = page.locator
    block = loc("#optical-events")
    picker, reveal = loc("#optical-event"), loc("#optical-reveal")
    result = loc("#optical-outcome")
    expect(reveal).to_be_visible()
    expect(picker).to_have_value("cohr-2026q4")
    expect(loc("#optical-cutoff")).to_contain_text("2026-08-12")
    assert loc("#optical-files details").count() == 6
    assert loc('#optical-files a[href^="https://static.cninfo.com.cn/"][href*="#page="]').count()
    assert not requests
    expect(result).to_be_empty()
    reveal.focus()
    reveal.press("Enter")
    expect(result).to_contain_text("−6.35")
    expect(loc(".opt-bar")).to_have_count(2)
    stress = loc(".opt-robustness")
    expect(stress).to_be_visible()
    stress.locator("summary").click()
    expect(stress).to_contain_text("−5.94")
    expect(stress).to_contain_text("其中 1 家")
    assert len(requests) == 1
    assert block.evaluate("n => n.scrollWidth <= n.clientWidth && n.getBoundingClientRect().right <= innerWidth")
    if out:
        out.mkdir(parents=True, exist_ok=True)
        block.screenshot(path=out / f"optical-{width}.png")
    picker.select_option("cohr-2027q1")
    expect(result).to_be_empty()
    expect(loc("#optical-cutoff")).to_contain_text("2026-11-04")
    expect(loc("#optical-files")).to_contain_text("整件代工")
    assert len(requests) == 1
    reveal.click()
    expect(result).to_contain_text("未覆盖")
    expect(loc(".opt-robustness")).to_have_count(0)
    expect(loc(".opt-bar")).to_have_count(0)
    assert len(requests) == 2

    # Withhold the first response while moving to another study.
    delayed = []
    page.route("**/api/optical-events/cohr-2026q4/outcome", lambda route: delayed.append(route))
    picker.select_option("cohr-2026q4")
    expect(reveal).to_be_visible()
    reveal.click()
    expect(result).to_contain_text("正在读取")
    picker.select_option("cohr-2026q3")
    expect(loc("#optical-cutoff")).to_contain_text("2026-05-06")
    delayed[0].fulfill(status=500)
    expect(result).to_be_empty()
    expect(loc(".opt-bar")).to_have_count(0)
    assert len(requests) == 3

    # Only test responses are modified. Reject a forged link, keep quoted HTML inert.
    def modified(route):
        response = route.fetch()
        data = response.json()
        data["event"]["source_url"] = "https://www.globenewswire.com.example.org/"
        item = data["companies"][0]["evidence"][0]
        item.update(source_url="https://static.cninfo.com.cn@example.org/a.pdf", quote="<b>test</b>")
        route.fulfill(response=response, json=data)

    page.route("**/api/optical-events/cohr-2026q2", modified)
    picker.select_option("cohr-2026q2")
    expect(loc("#optical-source")).to_contain_text("链接未核验")
    expect(loc("#optical-files blockquote").first).to_contain_text("<b>test</b>")
    expect(loc("#optical-files blockquote").first.locator("a,b")).to_have_count(0)
    expect(loc("#optical-source a")).to_have_count(0)
    assert not errors, errors
    page.close()
    print("PASS", width)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", choices=("chromium", "firefox"), default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in ("127.0.0.1", "localhost", "::1"):
        parser.error("本检查只用于本机服务。")
    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch(executable_path=args.executable)
        for width in (1440, 320):
            check(browser, args.base.rstrip("/"), width, args.out)
        browser.close()
