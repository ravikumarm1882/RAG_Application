"""Exercise the routed application with intercepted, synthetic account data."""
from pathlib import Path
import json
from html import escape
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect
from rag_training.pages import workspace_page
from scripts.check_answer_ui import handle, html, indexed, sent, session

output = Path(".rag/redesign")
output.mkdir(exist_ok=True)
base = "https://test.invalid"
scenario = {}
requests = []
privacy = dict(acknowledged=True, retention_days=0, history_enabled=True, sessions=[], deletion_enabled=False)
thread = dict(id="401d89e5-2c73-4b96-ba90-28bac9dc3458", title="Research notes",
              updated_at="2026-10-22T10:00:00Z", pinned=False, archived=False)


def serve(route):
    path = urlsplit(route.request.url).path
    if path in ("/auth/session", "/auth/me", "/ready", "/v1/models", "/v1/usage"):
        requests.append(path)
    if route.request.resource_type == "document" and path != "/admin":
        source = html.replace('data-mode="supabase"', 'data-mode="production"') if scenario.get("password") else html
        page = workspace_page(source, "/" if path == "/login" else path)
        if not session.get("ended"):
            initial = escape(json.dumps(dict(session, history_enabled=True)))
            page = page.replace('data-session="no"', f'data-session="yes" data-identity="{initial}"')
        return route.fulfill(content_type="text/html", body=page)
    if path == "/v1/documents" and "count_only=true" in route.request.url:
        return route.fulfill(json={"count":len(indexed)})
    if path == "/v1/documents" and scenario.get("job"):
        return route.fulfill(json={"job":scenario["job"], "documents":[]})
    if path == "/v1/documents/job" and scenario.get("job"):
        return route.fulfill(json=scenario["job"])
    if path == "/v1/documents" and scenario.get("offline"):
        return route.fulfill(status=503, json={"detail": "Try again"})
    if path == "/v1/organizations":
        return route.fulfill(json=[dict(id="demo",name="Research",
            role="owner" if scenario.get("managing") else "viewer",
            spaces=[dict(id="finance",name="Finance",kind="team",role="viewer",creator=session["id"])])])
    if path == "/v1/organizations/demo/members":
        return route.fulfill(json=dict(members=[dict(id="second",role="editor",monthly=1,email="team@example.org")],
                                       invites=[],grants=[],events=[]))
    if path == "/v1/privacy":
        if route.request.method == "POST":
            privacy["history_enabled"] = route.request.post_data_json["history_enabled"]
        return route.fulfill(json=privacy)
    if path == "/v1/privacy/retention-preview":
        return route.fulfill(json=dict(current_days=0, count=0, preview_id="test"))
    if path == "/auth/me" and route.request.method == "POST":
        session["display_name"] = route.request.post_data_json["display_name"]
    if path == "/v1/chats":
        from urllib.parse import parse_qs
        params = parse_qs(urlsplit(route.request.url).query)
        rows = [thread] if indexed else []
        if "page_size" in params:
            if scenario.get("many"):
                rows = [dict(thread, title=f"Chat {i}") for i in range(30)]
            start = int(params.get("offset", [0])[0])
            return route.fulfill(json=dict(total=len(rows), items=rows[start:start+int(params["page_size"][0])]))
        return route.fulfill(json=rows)
    if path == "/v1/chats/" + thread["id"]:
        return route.fulfill(json=dict(thread, turns=[dict(id=1, question="What changed?",
            selected_files=["second.txt"], action="retrieve", response=[])]))
    return handle(route)


with sync_playwright() as pw:
    browser = pw.chromium.launch(**({} if Path(pw.chromium.executable_path).exists() else {"channel": "chrome"}))
    page = browser.new_page()
    page.set_default_timeout(5000)
    page.route("**/*", serve)
    errors = []
    timings = {}
    page.on("pageerror", lambda error: (errors.append(str(error)), print(error, flush=True)))
    page.on("dialog", lambda dialog: dialog.accept())

    def visit(path, selector):
        page.goto(base + path)
        page.locator(selector).first.wait_for()
        elapsed = round(page.evaluate("performance.now()"))
        timings.setdefault(path, []).append(elapsed)
        assert not errors, errors
        assert page.locator("footer").count() == int(path in ("/", "/login"))
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= page.viewport_size["width"] + 1, (path, width)
        page.screenshot(path=output / f"{path.strip('/').replace('/', '-') or 'home'}-{w}.png")
        print(w, path, flush=True)

    for w in [1280, 390, 768]:
        page.set_viewport_size({"width": w, "height": 844})
        session["ended"] = True
        indexed.clear()
        visit("/", "#heroLinks a")
        page.screenshot(path=output / f"visitor-{w}.png")
        page.get_by_role("button", name="Billing", exact=True).click()
        expect(page.locator("#question")).to_contain_text("invoice")
        if w < 900:
            page.locator("#drawer").click()
            expect(page.locator("#publicLinks")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator("#drawer")).to_be_focused()
        if w == 1280:
            page.goto(base + "/login?next=https://outside.invalid")
            assert page.evaluate("workspace.destination()") == "/dashboard"
            page.goto(base + "/login?next=%2Fdocuments%2Fupload")
            assert page.evaluate("workspace.destination()") == "/documents/upload"
        page.goto(base + "/")
        page.locator("#heroLinks a").first.click()
        expect(page.locator("#signinDialog")).to_be_visible()
        assert page.url == base + "/"
        page.keyboard.press("Escape")
        expect(page.locator("#signinDialog")).not_to_be_visible()
        visit("/login", "#google")
        session["ended"] = False
        visit("/", "#heroLinks a[href='/documents/upload']")
        expect(page.locator("#heroLinks")).to_contain_text("Upload First Document")
        requests.clear()
        visit("/organizations", ".orgPanel")
        scenario["managing"] = True
        visit("/organizations", ".orgPanel")
        page.get_by_text("Manage workspaces, members and invitations").click()
        expect(page.get_by_text("Save Finance access")).to_be_visible()
        expect(page.get_by_text("Create workspace",exact=True)).to_be_visible()
        expect(page.get_by_text("Schedule deletion",exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        scenario["managing"] = False
        visit("/organizations", ".orgPanel")
        page.get_by_text("Finance · team · viewer").click()
        expect(page.locator("#actions")).to_contain_text("Finance")
        visit("/organizations", ".orgPanel")
        page.get_by_text("Open shared library").click()
        expect(page.locator("#actions")).to_contain_text("Research")
        expect(page.locator("#actions a[href='/documents/upload']")).not_to_be_visible()
        visit("/organizations", ".orgPanel")
        page.get_by_text("Open personal library").click()
        page.wait_for_url("**/dashboard")
        requests.clear()
        visit("/dashboard", "#actions a[href='/documents/upload']")
        assert not requests, requests
        expect(page.locator("#actions")).to_contain_text("Upload First Document")
        if w == 1280:
            scenario["job"] = dict(state="running", percent=42)
            page.reload()
            expect(page.locator("#feedback")).to_contain_text("42%")
            scenario["job"] = dict(state="failed", detail="Check this file")
            page.reload()
            expect(page.locator("#feedback")).to_contain_text("Check this file")
            scenario.clear()
            scenario["offline"] = True
            page.reload()
            expect(page.locator("#feedback a")).to_have_text("Retry")
            scenario.clear()
            page.locator("#feedback a").click()
            expect(page.locator("#actions")).to_contain_text("Upload First Document")
        visit("/documents/upload", "#upload")
        page.locator("#uploads").set_input_files(dict(name="bad.exe", mimeType="text/plain", buffer=b"data"))
        page.locator("#upload").click()
        expect(page.locator("#libraryStatus")).to_contain_text("unsupported format")
        page.locator("#uploads").set_input_files([dict(name=n, mimeType="text/plain", buffer=b"Notes")
                                                  for n in ["first.txt", "second.txt"]])
        page.locator("#upload").click()
        page.locator("#uploadResult button").click()
        expect(page.locator("#scopeNames button")).to_have_count(2)
        visit("/", "#heroLinks a[href='/documents']")
        visit("/dashboard", ".entry")
        visit("/documents", "#documents article")
        page.locator("#documents .entry a").first.click()
        expect(page.locator("#documents article")).to_have_count(1)
        page.screenshot(path=output / f"details-{w}.png")
        page.go_back()
        page.go_forward()
        expect(page.locator("#documents article")).to_have_count(1)
        page.go_back()
        page.get_by_text("Clear selection", exact=True).click()
        page.locator("#documents input[type=checkbox]").first.check()
        page.locator("#askSelected").click()
        expect(page.locator("#scopeNames button")).to_have_count(1)
        page.reload()
        expect(page.locator("#scopeNames")).to_contain_text("first.txt")
        visit("/chat", "#terms")
        expect(page.locator("#contextPanel")).to_be_visible()
        page.locator("#contextPanel summary").first.click()
        expect(page.locator("#chooseIndexed")).to_be_visible()
        page.locator("#contextPanel summary").first.click()
        page.locator("#kind").select_option("ask")
        page.locator("#terms").fill("Question")
        page.locator("#terms").press("Shift+Enter")
        page.locator("#terms").press("Enter")
        expect(page.locator("#results .question").first).to_be_visible()
        assert sent[-1]["files"] == ["first.txt"]
        expect(page.locator("#results .reply")).to_contain_text("Price")
        page.screenshot(path=output / f"answer-{w}.png")
        visit("/chat/history", "#chatList button")
        page.locator("#chatList button").first.click()
        expect(page.locator("#scopeNames")).to_contain_text("second.txt")
        expect(page.locator("#results")).to_contain_text("What changed?")
        indexed.remove("second.txt")
        page.reload()
        expect(page.locator("#contextNotice")).to_contain_text("unavailable")
        assert page.evaluate("workspace.blocked()")
        indexed.append("second.txt")
        page.locator("#accountToggle").click()
        page.locator("#menuProfile").click()
        expect(page.locator("#displayName")).to_be_visible()
        assert urlsplit(page.url).path == "/profile"
        page.locator("#displayName").fill(f"Reader {w}")
        page.locator("#profileForm [type=submit]").click()
        expect(page.locator("#profileStatus")).to_have_text("Profile saved.")
        page.reload()
        expect(page.locator("#displayName")).to_have_value(f"Reader {w}")
        visit("/preferences", "#personalPanel")
        if page.locator("#displayOpen").is_visible():
            page.locator("#displayOpen").click()
        else:
            page.locator("#accountToggle").click()
            page.locator("#menuAppearance").click()
        page.locator("#displayForm [name=theme]").select_option("dark")
        page.locator("#displayForm [name=contrast]").select_option("high")
        page.locator("#displayForm [type=submit]").click()
        expect(page.locator("#displayDialog")).not_to_be_visible()
        page.reload()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.screenshot(path=output / f"dark-{w}.png")
        if page.locator("#displayOpen").is_visible():
            page.locator("#displayOpen").click()
        else:
            page.locator("#accountToggle").click()
            page.locator("#menuAppearance").click()
        page.locator("#displayForm [name=theme]").select_option("light")
        page.locator("#displayForm [name=contrast]").select_option("system")
        page.locator("#displayForm [type=submit]").click()
        expect(page.locator("#displayDialog")).not_to_be_visible()
        visit("/settings", "#privacyCenter")
        expect(page.locator("#acknowledged")).to_be_checked()
        page.locator("#saveHistory").click()
        saved = page.locator("#saveHistory").is_checked()
        page.locator("#preferences [type=submit]").click()
        expect(page.locator("#privacyStatus")).to_have_text("Privacy preferences saved.")
        page.reload()
        expect(page.locator("#acknowledged")).to_be_checked()
        assert page.locator("#saveHistory").is_checked() == saved
        if w < 900:
            page.locator("#drawer").click()
            expect(page.locator("#rail")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator("#drawer")).to_be_focused()
        session["role"] = "super_admin"
        visit("/admin", "#people")
        session["role"] = "user"
        visit("/profile", "#displayName")
        page.locator("#headerLogout").click()
        expect(page.locator("#heroLinks")).to_contain_text("Get Started")
        expect(page.locator("#rail")).not_to_be_visible()
    session["ended"] = False
    scenario["many"] = True
    indexed[:] = [f"report-{i}.txt" for i in range(30)]
    visit("/documents", "#documentsPages")
    page.locator("#documents input[type=checkbox]").first.check()
    page.locator("#documentsPages").get_by_text("Next").click()
    expect(page.locator("#documents article")).to_have_count(5)
    page.locator("#documentsPages").get_by_text("Previous").click()
    expect(page.locator("#documents input[type=checkbox]").first).to_be_checked()
    visit("/chat/history", "#chatListPages")
    page.locator("#chatListPages").get_by_text("Next").click()
    expect(page.locator("#chatList button")).to_have_count(5)
    expect(page.locator("#chatList")).to_contain_text("Chat 29")
    scenario.clear()
    session["ended"] = True
    scenario["password"] = True
    page.goto(base + "/")
    page.locator("#heroLinks a").last.click()
    expect(page.locator("#username")).to_be_focused()
    page.locator("#password").fill("fixture")
    page.locator("#dismissLogin").click()
    page.locator("#heroLinks a").last.click()
    expect(page.locator("#password")).to_have_value("")
    page.goto(base + "/login?next=%2Fchat")
    page.locator("#username").fill("fixture")
    page.locator("#password").fill("fixture")
    page.locator("#signIn").click()
    expect(page).to_have_url(base + "/chat")
    expect(page.locator("#terms")).to_be_visible()
    assert not errors, errors
    browser.close()
    report = {path: {"samples_ms": values, "max_ms": max(values)} for path, values in timings.items()}
    (output / "page-timings.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Synthetic route timings (ms)", report)
