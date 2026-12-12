"""Exercise the optional dated evidence atlas and the retrospective profit reveal."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def scenario(browser, base, width, height, out):
    page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
    paths, errors = [], []
    page.on("request", lambda r: paths.append(urlsplit(r.url).path + "?" + urlsplit(r.url).query))
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
    page.goto(base + "/", wait_until="networkidle")
    get = page.locator
    expect(get("#profit-reveal")).to_be_enabled()
    assert not any(p.endswith("/api/profit-case?reveal=true") or "/api/ai-atlas?" in p for p in paths)
    assert "517.94" not in get("#profit-case").inner_text()
    get("#profit-reveal").click()
    expect(get("#profit-receipt")).to_contain_text("517.94")
    expect(get("#profit-receipt")).to_contain_text("+8.26%")
    get("#profit-receipt summary").click()
    expect(get("#profit-receipt tbody tr")).to_have_count(8)
    expect(get("#profit-receipt")).to_contain_text("−7.82%")
    if out:
        out.mkdir(parents=True, exist_ok=True)
        get("#profit-case").screenshot(path=out / f"profit-{width}.png")
    assert sum("/api/profit-case?reveal=true" in p for p in paths) == 1
    get("#profit-reveal").click()
    expect(get("#profit-receipt")).not_to_contain_text("517.94")

    get("#ai-atlas > summary").click()
    expect(get("#atlas-status")).to_contain_text("可查")
    expect(get("#atlas-company")).to_have_value("DeepSeek")
    expect(get("#atlas-record")).to_contain_text("DeepSeek-R1")
    get("#atlas-record summary").first.click()
    expect(get("#atlas-record")).to_contain_text("百度")
    if out:
        get("#ai-atlas").screenshot(path=out / f"atlas-{width}.png")
    get("#atlas-scope").select_option("hk_reference")
    get("#atlas-filter").fill("小米")
    expect(get("#atlas-record")).to_contain_text("01810.HK")
    expect(get("#atlas-record")).to_contain_text("港股参考")
    expect(get("#atlas-record")).not_to_contain_text("A 股研究池")
    get("#atlas-date").fill("2026-02-12")
    get("#atlas-date").dispatch_event("change")
    expect(get("#atlas-status")).to_contain_text("2026-02-12")
    expect(get("#atlas-record")).not_to_contain_text("MiMo-V2-Pro")
    assert all(get(v).evaluate("el => el.scrollWidth <= el.clientWidth + 2")
               for v in ("html", "#ai-atlas", "#profit-case"))
    assert not errors, errors
    page.close()
    print(f"PASS {width}×{height}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", choices=("chromium", "firefox"), default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("Use a local classroom app only")
    with sync_playwright() as play:
        browser = getattr(play, args.browser).launch(executable_path=args.executable)
        try:
            for w, h in ((1440, 900), (390, 844), (320, 640)):
                scenario(browser, args.base.rstrip("/"), w, h, args.out)
        finally:
            browser.close()
