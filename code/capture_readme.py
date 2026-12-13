"""Capture the offline website, leaving the original cover untouched.

After starting the local app with FINGRAPH_OFFLINE=1:
    pip install playwright Pillow
    python -m playwright install chromium
    python code/capture_readme.py
Use --out for a dry run, --executable for an installed Chromium browser.
"""
import argparse
from io import BytesIO
from math import ceil, floor
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image
from playwright.sync_api import expect, sync_playwright


def capture(page, path, selector=None, *, start=None):
    # Return sticky navigation to its natural position before capturing the
    # document. Element.screenshot() can pin the header across a tall section.
    page.mouse.move(0, 0)
    page.evaluate("""async () => {
      scrollTo({top:0, behavior:'instant'});
      await document.fonts.ready;
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    }""")
    width = page.viewport_size["width"]
    height, overflow = page.evaluate("""() => [
      document.documentElement.scrollHeight, document.documentElement.scrollWidth - innerWidth
    ]""")
    assert overflow <= 1, (path, overflow)
    clip = None
    if selector:
        node = page.locator(selector)
        box = node.bounding_box()
        assert box and node.evaluate("el => el.scrollWidth <= el.clientWidth + 1"), selector
        # Keep both page gutters and a little breathing room around the section.
        top = page.locator(start).bounding_box()["y"] if start else box["y"]
        y = floor(top) - 12
        height = ceil(box["y"] + box["height"]) + 12 - y
        clip = dict(x=0, y=y, width=width, height=height)
    png = page.screenshot(full_page=True, clip=clip, animations="disabled")
    image = Image.open(BytesIO(png))
    assert image.size == (width, height), (path, image.size, width, height)
    if path.suffix == ".webp":
        image.save(path, lossless=True)
    else:
        path.write_bytes(png)
    print(f"{path.name}: {width} × {height}")


def home(page, base, out, mobile):
    page.goto(base + "/", wait_until="networkidle")
    get = page.locator
    for selector in ("#chart svg", "#plotter svg", "#rag-data table", "#shadow-data table",
                     "#backtest-rows tr", "footer"):
        get(selector).first.wait_for(state="visible")
    expect(get("#demo-status")).to_contain_text("已载入")
    expect(get("#source-path a")).to_have_count(2)
    # Activate below-the-fold observers before capturing the whole document.
    page.evaluate("""async () => {
      for (let y=0; y<document.documentElement.scrollHeight; y+=innerHeight*.75) {
        scrollTo({top:y, behavior:'instant'});
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      }
    }""")
    assert get(".industry").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    capture(page, out / ("showcase-mobile.webp" if mobile else "showcase-full.webp"))
    capture(page, out / ("workspace-mobile.png" if mobile else "workspace-paper.png"), "#agent")

    suffix = "-mobile.webp" if mobile else ".webp"
    get("#ai-atlas > summary").click()
    expect(get("#atlas-record")).to_contain_text("DeepSeek-R1")
    get("#atlas-record summary").first.click()
    expect(get("#atlas-record")).to_contain_text("百度")
    capture(page, out / ("ai-atlas" + suffix), "#ai-atlas", start="#method > .section-head")
    get("#f02 > summary").click()
    expect(get("#f02 ol li")).to_have_count(3)
    capture(page, out / ("f02-proof" + suffix), "#f02", start="#evidence > .section-head")
    get("#profit-reveal").click()
    expect(get("#profit-receipt")).to_contain_text("517.94")
    get("#profit-receipt summary").click()
    expect(get("#profit-receipt tbody tr")).to_have_count(8)
    expect(get("#profit-receipt")).to_contain_text("−7.82%")
    capture(page, out / ("profit-demo" + suffix), "#profit-case")


def chat(page, base, out, mobile):
    page.goto(base + "/chat", wait_until="networkidle")
    expect(page.locator("#chat-send")).to_be_visible()
    expect(page.locator("#chat-empty")).to_be_visible()
    capture(page, out / ("chat-mobile.png" if mobile else "chat-desktop.png"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "docs/assets")
    parser.add_argument("--executable")
    parser.add_argument("--chat-only", action="store_true", help="Capture the standalone /chat page instead")
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in ("127.0.0.1", "localhost", "::1"):
        parser.error("Use a local offline server.")
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip("/")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.executable)
        for width, height in ((1440, 1000), (390, 844)):
            page = browser.new_page(viewport=dict(width=width, height=height),
                                    reduced_motion="reduce", locale="zh-CN")
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
            capture_route = chat if args.chat_only else home
            capture_route(page, base, args.out, width == 390)
            assert not errors, errors
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
