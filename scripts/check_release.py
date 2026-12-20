"""Check release metadata without credentials or a published tag (Python 3.11+)."""
from pathlib import Path
import re
import tomllib

from publish_releases import plan


def main():
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    tag = f"v{version}"
    notes = Path("CHANGELOG.md").read_text(encoding="utf-8")
    heading = re.search(r"^## (.+)$", notes, re.M)
    if not heading or not heading[1].startswith(tag + " — "):
        raise SystemExit(f"Expected the first changelog section to describe {tag}")
    # Iterating the plan also validates section bodies and duplicate headings.
    list(plan())
    print(f"Checked {tag} release metadata")


if __name__ == "__main__":
    main()
