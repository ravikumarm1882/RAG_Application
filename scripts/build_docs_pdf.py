"""Render the five trusted output guides with Markdown and Playwright.

Install with python -m pip install markdown playwright, then
python -m playwright install chromium (or use installed Google Chrome).
Run python scripts/build_docs_pdf.py from the checkout.
"""
from html import escape
from pathlib import Path
import re

import markdown
from playwright.sync_api import sync_playwright

OUTPUT = Path(__file__).resolve().parents[1] / "output"
GUIDES = (
    "01-overview-and-architecture", "02-design-and-concepts",
    "03-development-guide", "04-supabase-postgres-auth-setup", "05-testing-overview",
)
CSS = """
@page {size: A4; margin: 0}
* {box-sizing:border-box}
body {margin:0; color:#233c49; font:11pt/1.46 "Segoe UI", Arial, sans-serif}
section {position:relative; width:210mm; height:296.6mm; padding:14mm 17mm;
         break-after:page; border-top:2.3mm solid #08756c}
section:last-child {break-after:auto}
header, footer {display:flex; align-items:center; justify-content:space-between;
                font-size:9pt; color:#446475; font-weight:600}
header {height:9mm; margin-bottom:7mm; text-transform:uppercase; letter-spacing:1.3px}
header b {font-size:14pt; text-transform:none; letter-spacing:-.4px; color:#00695f}
header i {font-style:normal; padding:4px 9px; background:#d8f4e9; color:#005c54}
footer {position:absolute; bottom:10mm; left:17mm; right:17mm;
        padding-top:3mm; border-top:1px solid #c5d8d7}
main {height:245mm}
article {display:flow-root}
h1,h2,h3 {line-height:1.15; color:#123849; letter-spacing:-.5px}
h1 {font-size:25pt; margin:0 0 5mm}
h2 {font-size:16pt; margin:5mm 0 3mm}
article>h2:first-child {margin-top:0; font-size:22pt}
h3 {font-size:13pt; color:#08675e; margin:4.4mm 0 2mm}
p,ul,ol {margin:0 0 3mm}
li {padding-left:1.2mm; margin-bottom:1.6mm}
ul,ol {padding-left:6mm}
li::marker {font-weight:bold; color:#007267}
strong {color:#123849}
code {font: .91em/1.35 Consolas,"Liberation Mono",monospace; color:#006158; overflow-wrap:anywhere}
pre {padding:3.6mm 4mm; margin:3.4mm 0; border-radius:5px; background:#103545;
     white-space:pre-wrap; overflow-wrap:anywhere}
pre code {font-size:9.7pt; color:#f2faf8}
table {width:100%; border-collapse:collapse; font-size:10.3pt; line-height:1.35; margin:3mm 0 4mm}
th,td {padding:2.1mm 2.6mm; text-align:left; vertical-align:top; border-bottom:1px solid #d4e1e1}
th {background:#155566; color:white}
td:first-child {color:#123849;font-weight:600; min-width:29mm}
td:first-child code {white-space:nowrap}
td:first-child:has(code) {width:32%}
tr:nth-child(even) {background:#eef6f5}
blockquote {border-left:3px solid #088f7d; background:#e5f6f1; padding:3.2mm; margin:4mm 0}
blockquote p {margin:0}
a {color:#006e66; text-underline-offset:2px}
article>:last-child {margin-bottom:0}
"""


def render(browser, name):
    source = (OUTPUT / f"{name}.md").read_text(encoding="utf-8")
    title = escape(source.splitlines()[0].removeprefix("# "))
    parts = re.split(r"\n---\n", source)
    html = f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{title}</title><style>{CSS}</style>"
    for index, part in enumerate(parts, 1):
        body = markdown.markdown(part, extensions=["tables", "fenced_code", "sane_lists"])
        html += (f"<section><header><b>DocGems</b><span>Technical guides &nbsp; "
                 f"<i>{name[:2]} / 05</i></span></header><main><article>{body}</article></main>"
                 f"<footer><span>{title}</span><span>{index:02} &nbsp; / &nbsp; "
                 f"{len(parts):02}</span></footer></section>")
    page = browser.new_page()
    page.route("**/*", lambda route: route.abort())
    page.emulate_media(media="print")
    page.set_content(html + "</html>")
    scales = page.evaluate("""async () => {
      await document.fonts.ready;
      return [...document.querySelectorAll('article')].map(a => {
        const box=a.parentElement;
        for(let percent=100; percent>=82; percent--) {
          a.style.zoom=percent/100;
          if(a.getBoundingClientRect().height <= box.clientHeight &&
             a.scrollWidth <= a.clientWidth+1) return percent;
        }
        return 0;
      });
    }""")
    if not all(scales):
        raise ValueError(f"{name} needs an editorial page break: {scales}")
    page.pdf(path=OUTPUT / "pdf" / f"{name}.pdf", prefer_css_page_size=True,
             print_background=True, tagged=True, outline=True)
    print(name, scales)
    page.close()


def main():
    (OUTPUT / "pdf").mkdir(exist_ok=True)
    with sync_playwright() as engine:
        chromium = engine.chromium
        options = {} if Path(chromium.executable_path).exists() else {"channel": "chrome"}
        with chromium.launch(**options) as browser:
            for name in GUIDES:
                render(browser, name)


if __name__ == "__main__":
    main()
