"""Inline the shared display controls to preserve the existing same-origin CSP."""
from pathlib import Path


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
