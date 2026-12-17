"""Whether a tag changes anything the release ships: python3 tools/ships.py vX.Y.Z

Prints deploy=true or deploy=false, for the release workflow's $GITHUB_OUTPUT and the push hook, and on stderr why.
The release builds the package and publishes it, and sos-site builds and deploys from the tag it pins, docs/ and
recipes/ included. A tag whose every change since the v* tag before it is under design/, tests/, tools/, .github/ or
.claude/, a root *.md other than README.md (the package's readme), or the version line alone in pyproject.toml or
sosforge/meta.py, which every tag bumps, leaves the release nothing to ship: the push hook refuses it, and a release
that gets one anyway skips its build (design/v0/v0.9.41.md; stevenpenza.com's release standard, its
design/v0/v0.7.268.md). Anything else, a first tag, or a tag git can't place ships.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUIET_DIRS = ("design/", "tests/", "tools/", ".github/", ".claude/")
# The files every tag changes for its version, and the one line that change is.
VERSION_LINES = {"pyproject.toml": re.compile(r'^version = "[^"]*"$'),
                 "sosforge/meta.py": re.compile(r'^VERSION = "[^"]*"$')}


def deploys(path: str) -> bool:
    """Return whether a changed path is one the release or sos-site ships from: everything but the quiet folders and root markdown other than README.md. Tested in tools/test_ships.py with each quiet kind beside the package, the recipes, the docs, README.md, the lock and a nested README."""
    if path.startswith(QUIET_DIRS):
        return False
    return not ("/" not in path and path.endswith(".md") and path != "README.md")


def git(repo: Path, *args: str) -> str | None:
    """Return one git command's output in the repo, or None when it fails. Tested in tools/test_ships.py through decide."""
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def version_only(repo: Path, prev: str, tag: str, path: str) -> bool:
    """Return whether a version file's change between the two tags is its version line and nothing else. Tested in tools/test_ships.py through decide: a bump alone is quiet, a bump with a new dependency ships."""
    line = VERSION_LINES.get(path)
    diff = git(repo, "diff", "-U0", prev, tag, "--", path) if line else None
    if diff is None:
        return False
    changed = [d[1:] for d in diff.splitlines() if d.startswith(("+", "-")) and not d.startswith(("+++", "---"))]
    return bool(changed) and all(line.match(c) for c in changed)


def decide(tag: str, repo: Path = ROOT) -> tuple[bool, str]:
    """Return whether the tag ships and why: the paths changed since the v* tag before it, or that there is none. Tested in tools/test_ships.py on a scratch repo: a first tag, a quiet tag with its version bump, one changing the package after it, and an unknown tag."""
    prev = (git(repo, "describe", "--tags", "--abbrev=0", "--match", "v*", f"{tag}^") or "").strip()
    if not prev:
        return True, f"{tag} has no v* tag before it"
    names = git(repo, "diff", "--name-only", prev, tag)
    if names is None:
        return True, f"git can't compare {prev} with {tag}"
    shipped = [p for p in names.splitlines() if deploys(p) and not version_only(repo, prev, tag, p)]
    if shipped:
        return True, f"{tag} changes {', '.join(shipped[:5])}{' and more' if len(shipped) > 5 else ''} since {prev}"
    return False, f"{tag} changes nothing the release ships since {prev}"


if __name__ == "__main__":
    ship, why = decide(sys.argv[1])
    print(why, file=sys.stderr)
    print(f"deploy={'true' if ship else 'false'}")
