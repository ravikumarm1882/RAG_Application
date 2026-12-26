"""Inline the shared display controls to preserve the existing same-origin CSP."""
from pathlib import Path
import re


def error_page(status):
    from fastapi.responses import HTMLResponse
    title = "Access denied" if status == 403 else "Page not found"
    return HTMLResponse(
        f'<!doctype html><html lang="en"><meta name="viewport" content="width=device-width">'
        f'<title>{title} | DocGems</title><main><h1>{title}</h1>'
        '<a href="/dashboard">Dashboard</a> · <a href="/">Home</a></main></html>',
        status_code=status, headers={"Cache-Control": "no-store",
                                    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"})


def workspace_page(page, path):
    def asset(name):
        return Path(__file__).with_name("workspace." + name).read_text(encoding="utf-8")

    shell, landing = asset("html").split("<!-- public -->")
    # Only the public response includes the illustration, marketing sections and footer.
    pieces = re.split(r"<!-- route:([a-z-]+) -->", page)
    parts = dict(zip(pieces[1::2], pieces[2::2]))
    header = pieces[0] + parts["appearance-button"] + parts["docs-end"]
    art = parts["art"]
    actions = parts["actions"]
    modules = parts["modules"]
    before, sample = parts["scripts"].split("/* examples:start */")
    scripts = before + sample.split("/* examples:end */")[1]
    content = ""
    if path == "/":
        scripts = parts["scripts"]
        content = (landing.replace("<!-- illustration -->", art)
                   .replace("<!-- demo -->", parts["examples"])
                   .replace("<!-- evaluation -->", parts["evaluation"].split("</main>")[0]))
    return (header.replace('</head>', '<style>' + asset("css") + '</style></head>')
            .replace('<body ', '<body data-page="' + ('home' if path == '/' else 'app') + '" ')
            + "</div>" + shell + content + '<div hidden>' + actions + modules + '</main>'
            + scripts.replace('</body>', '<script>' + asset("js") + '</script></body>'))


def page_with_appearance(name):
    page = Path(__file__).with_name(name).read_text(encoding="utf-8")
    component = Path(__file__).with_name("appearance.html").read_text(encoding="utf-8")
    style, controls = component.split("<!-- controls -->", 1)
    menu = Path(__file__).with_name("account_menu.html").read_text(encoding="utf-8")
    css, rest = menu.split("<!-- controls -->", 1)
    buttons, behavior = rest.split("<!-- behavior -->", 1)
    return (page.replace("</head>", style + css + "</head>", 1)
            .replace("</div></header>", buttons + "</div></header>", 1)
            .replace("<!-- appearance -->", controls + behavior, 1))
