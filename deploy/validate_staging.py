"""Interactive HTTPS acceptance test. No passwords or session files."""
import argparse
import re
import sys
from uuid import UUID


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def validate_target(origin, workspace):
    check(re.fullmatch(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+", origin), "Use an HTTPS hostname")
    parts = workspace.removeprefix("org-").split(".")
    check(workspace.startswith("org-") and len(parts) in (1, 2)
          and all(str(UUID(part)) == part for part in parts), "Use a shared workspace ID")


def exercise(api, origin, workspace, member):
    headers = {"Origin": origin, "X-DocGems-Workspace": workspace}
    listing = api.get(origin + "/v1/documents?count_only=true", headers=headers, max_redirects=0)
    expected = 200 if member else 404
    check(listing.status == expected, "Unexpected document access")
    if member:
        check(listing.json()["count"] > 0, "Missing synthetic document")
    query = {"question": "What is the staging lighthouse code?"}
    for route in ("retrieve", "ask"):
        response = api.post(origin + "/v1/" + route, headers=headers, data=query,
                            max_redirects=0, timeout=180000)
        check(response.status == expected, "Unexpected " + route + " access")
        if member:
            result = response.json()
            if route == "retrieve":
                found = any("CORAL742" in row["text"] for row in result)
            else:
                found = result["status"] == "answered" and any(
                    "CORAL742" in claim["text"] and claim["citations"] for claim in result["claims"])
            check(found, "Synthetic evidence missing from " + route)


def run(browser, origin, workspace):
    identities = set()
    for role in ("member", "outsider"):
        context = browser.new_context()
        api = context.request
        try:
            health = api.get(origin + "/health", max_redirects=0)
            check(health.status == 200 and health.json() == {"status": "ok"}, "Public HTTPS failed")
            check(api.get(origin + "/auth/session", max_redirects=0).status == 401, "Expected anonymous session")
            page = context.new_page()
            print("Complete Google sign-in as the staging " + role, flush=True)
            page.goto(origin + "/auth/google", wait_until="commit")
            page.wait_for_url(origin + "/", timeout=300000)
            session = api.get(origin + "/auth/session", max_redirects=0)
            check(session.status == 200, "Sign-in failed")
            user = session.json()
            try:
                check(user["id"] and user["id"] not in identities, "Use distinct accounts")
                identities.add(user["id"])
                exercise(api, origin, workspace, role == "member")
            finally:
                logout = api.post(origin + "/auth/logout", max_redirects=0,
                                  headers={"Origin": origin, "X-DocGems-Session": user["session_id"]})
                check(logout.status == 200 and api.get(origin + "/auth/session").status == 401,
                      "Sign-out failed")
            print(role, "passed")
        finally:
            context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origin")
    parser.add_argument("workspace")
    args = parser.parse_args()
    try:
        validate_target(args.origin, args.workspace)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            run(playwright.chromium.launch(headless=False), args.origin, args.workspace)
    except RuntimeError as error:
        sys.exit(str(error))
    except Exception as error:
        sys.exit("Acceptance test failed (" + type(error).__name__ + "). Check browser, sign-in and staging settings.")
