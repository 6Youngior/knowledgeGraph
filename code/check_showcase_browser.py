"""Optional browser acceptance check for the course showcase.

Start the FastAPI server first, then run:
    python code/check_showcase_browser.py
Requires Playwright and a local Edge/Chromium installation.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("需要 Playwright：pip install playwright 并安装浏览器。", file=sys.stderr)
    raise SystemExit(2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=".fingraph/showcase-check")
    parser.add_argument("--executable", help="optional Chromium path instead of local Edge")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    console: list[str] = []
    errors: list[str] = []
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                executable_path=args.executable, channel=None if args.executable else "msedge", headless=True
            )
        except Exception:
            browser = p.chromium.launch(headless=True)

        context = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            reduced_motion="reduce",
        )
        page = context.new_page()
        page.on("console", lambda message: console.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{args.base}/", wait_until="networkidle", timeout=90000)
        page.wait_for_selector("#chart svg", timeout=30000)
        page.wait_for_function(
            "() => document.querySelector('#demo-status')?.textContent?.includes('已载入')",
            timeout=30000,
        )
        assert "FinGraghAgent" in page.title()
        heading = page.locator("h1").inner_text()
        assert "FinGragh" in heading and "Agent" in heading, heading
        assert page.locator("#stock-symbol").inner_text() == "688256.SH"
        assert page.locator("#source-path a").count() == 2
        assert "海光信息" in page.locator("#plot-key").inner_text()
        assert page.locator("#plotter svg").count() == 1
        assert page.locator("#actual-value").inner_text() == "—"
        page.screenshot(path=str(out / "cover.png"), clip={
            "x": 0, "y": 0, "width": 1440, "height": page.locator(".hero").evaluate(
                "hero => Math.ceil(hero.getBoundingClientRect().bottom)"
            ),
        })
        page.wait_for_selector("#rag-data table")
        page.wait_for_selector("#shadow-data table")
        page.wait_for_selector("#backtest-rows tr")
        page.evaluate("""async () => {
          await document.fonts.ready;
          const frame = () => new Promise(r => requestAnimationFrame(r));
          for (let y = 0; y < document.body.scrollHeight; y += innerHeight * .75) {
            window.scrollTo({top:y,behavior:'instant'});
            await frame(); await frame();
          }
          window.scrollTo({top:0,behavior:'instant'});
          await frame(); await frame();
        }""")
        page.screenshot(path=str(out / "showcase-full.png"), full_page=True)
        page.locator('.nav a[href="#agent"]').click()
        assert page.url.endswith("#agent")
        page.mouse.move(1, 1)
        page.screenshot(path=str(out / "research-desk.png"))
        page.goto(f"{args.base}/?date=2026-10-19", wait_until="networkidle", timeout=90000)
        assert page.locator("#stock-symbol").inner_text() == "300499.SZ"
        assert page.locator("#predicted-value").inner_text() != "—"
        assert page.locator("#chart svg path.forecast-line").count() == 1
        assert page.locator("#chart svg path.history-line").count() == 1
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        page.screenshot(path=str(out / "desktop-top.png"))
        page.locator("#replay").screenshot(path=str(out / "desktop-replay.png"))

        page.locator("#reveal").click()
        page.wait_for_function(
            "() => !document.querySelector('#actual-value')?.classList.contains('is-hidden')",
            timeout=15000,
        )
        assert page.locator("#actual-value").inner_text() != "—"
        assert page.locator("#chart svg path.actual-line").count() == 1
        page.locator("#replay").screenshot(path=str(out / "desktop-replay-revealed.png"))

        page.select_option("#case-select", "2026-08-24")
        page.wait_for_function(
            "() => document.querySelector('#stock-symbol')?.textContent === '300394.SZ'",
            timeout=30000,
        )
        assert "光模块" in page.locator("#peer-graph").inner_text()
        page.locator("#reveal").click()
        page.wait_for_function(
            "() => !document.querySelector('#actual-value')?.classList.contains('is-hidden')",
            timeout=15000,
        )
        assert page.locator("#actual-value").inner_text() != "—"

        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            reduced_motion="reduce",
        )
        mobile_page = mobile.new_page()
        mobile_page.on("console", lambda message: console.append(f"mobile: {message.text}") if message.type == "error" else None)
        mobile_page.on("pageerror", lambda error: errors.append(f"mobile: {error}"))
        mobile_page.goto(f"{args.base}/?date=2026-10-19&symbol=300499.SZ", wait_until="networkidle", timeout=90000)
        mobile_page.wait_for_selector("#chart svg", timeout=30000)
        assert mobile_page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        mobile_page.screenshot(path=str(out / "mobile-top.png"))
        mobile_page.screenshot(path=str(out / "mobile-full.png"), full_page=True)

        summary = {
            "title": page.title(),
            "status": page.locator("#demo-status").inner_text(),
            "desktop_width": page.evaluate("document.documentElement.scrollWidth"),
            "mobile_width": mobile_page.evaluate("document.documentElement.scrollWidth"),
            "console_errors": console,
            "page_errors": errors,
        }
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        browser.close()

    return 1 if console or errors else 0


if __name__ == "__main__":
    sys.exit(main())
