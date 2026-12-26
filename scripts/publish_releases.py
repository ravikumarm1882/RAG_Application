"""Preview releases locally or publish missing versions from main in CI."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import time


def output(*args):
    return subprocess.check_output(args, text=True, encoding="utf-8").strip()


def plan():
    changelog = Path("CHANGELOG.md").read_text(encoding="utf-8")
    sections = {}
    for section in re.split(r"^## ", changelog, flags=re.M)[1:]:
        heading, _, body = section.partition("\n")
        tag, _, title = heading.partition(" \u2014 ")
        if tag in sections or not title.strip() or not body.strip():
            raise ValueError(f"Invalid or duplicate changelog entry: {heading}")
        sections[tag] = (title.strip(), body.strip())

    tags = output("git", "tag", "--merged", "HEAD", "--sort=version:refname")
    versions = [t for t in tags.splitlines() if re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2,3}", t)]
    versions.sort(key=lambda tag: tuple(map(int, tag[1:].split("."))))
    previous = None
    for tag in versions:
        if tag in sections:
            title, notes = sections[tag]
        else:
            title = "Changes"
            commits = f"{previous}..{tag}" if previous else tag
            notes = output("git", "log", "--no-merges", "--format=- %s", commits)
            if not notes:
                raise ValueError(f"Add release notes for {tag} to CHANGELOG.md")
        yield tag, f"DocGems {tag} - {title}", notes
        previous = tag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    publish = parser.parse_args().publish
    releases = list(plan())
    if not publish:
        for _, title, body in releases:
            print(title, body, sep="\n")
        return

    pages = output("gh", "api", "--paginate", "--slurp",
                   "repos/{owner}/{repo}/releases?per_page=100")
    existing = {r["tag_name"] for page in json.loads(pages) for r in page}
    for tag, title, notes in releases:
        if tag in existing:
            continue
        latest = "true" if tag == releases[-1][0] else "false"
        subprocess.run(["gh", "release", "create", tag, "--verify-tag",
                        "--title", title, "--notes-file", "-", f"--latest={latest}"],
                       input=notes, text=True, encoding="utf-8", check=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
