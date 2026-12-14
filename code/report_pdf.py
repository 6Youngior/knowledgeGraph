"""Render a local research report to a downloadable PDF."""

from html import escape
from html.parser import HTMLParser
from threading import Lock
from urllib.parse import urlsplit


_RENDER_LOCK = Lock()
_TAGS = {"div", "h1", "h2", "h3", "h4", "p", "ul", "ol", "li", "table",
         "thead", "tbody", "tr", "th", "td", "strong", "em", "a", "br"}
_CSS = """
body { font-family: sans-serif; font-size: 10pt; color: #24251f; line-height: 1.45; }
h1 { font-size: 22pt; margin: 0 0 11pt; }
h2 { font-size: 15pt; border-top: 1px solid #d1c9b9; padding-top: 6pt; }
h3 { font-size: 12pt; } h4 { font-size: 10.5pt; }
h1, h2, h3, h4 { page-break-after: avoid; }
p { margin: 0 0 6pt; }
table { width: 100%; border-collapse: collapse; margin-bottom: 8pt; page-break-inside: avoid; }
thead { background: #eee9dd; }
th, td { padding: 4pt; border-bottom: 1px solid #d1c9b9; font-size: 9pt; text-align: left; }
a { color: #235e54; }
"""


class ReportMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in _TAGS:
            href = dict(attrs).get("href") if tag == "a" else None
            try:
                url = urlsplit(href or "")
                allowed = url.scheme in {"http", "https"} and url.hostname and not (url.username or url.password)
            except ValueError:
                allowed = False
            attribute = f' href="{escape(href, quote=True)}"' if allowed else ""
            self.parts.append(f"<{tag}{attribute}>")

    def handle_endtag(self, tag):
        if tag in _TAGS and tag != "br":
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        self.parts.append(escape(data))


def research_pdf(markup, day):
    import pymupdf

    parser = ReportMarkup()
    parser.feed(markup)
    parser.close()
    media = pymupdf.paper_rect("a4")
    content = media + (42, 38, -42, -38)

    def page_rect(number, _filled):
        if number >= 48:
            raise ValueError("报告超过 48 页，请缩小会话内容。")
        return media, content, None

    with _RENDER_LOCK:
        story = pymupdf.Story("<html><body>" + "".join(parser.parts) + "</body></html>", user_css=_CSS)
        with story.write_with_links(page_rect) as document:
            document.set_metadata({"title": f"研究会话报告-{day}"})
            return document.tobytes(garbage=4, deflate=True)
