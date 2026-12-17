"""Tests for tools/ships.py, which says whether a tag changes anything the release ships (design/v0/v0.9.41.md)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ships  # noqa: E402

# A temporary repo commits without this Mac's git config, the same here and on CI's runner.
TMP_GIT = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
PYPROJECT = '[project]\nname = "t"\nversion = "{v}"\ndependencies = [{deps}]\n'


def git(repo: Path, *args: str) -> None:
    """Run git in the scratch repo. Helper; not itself tested."""
    subprocess.run(["git", "-C", str(repo), *args], env=TMP_GIT, check=True, capture_output=True)


def version(repo: Path, tag: str, files: dict[str, str], deps: str = "") -> None:
    """Write the files and the tag's version into pyproject.toml and sosforge/meta.py, commit and tag. Helper; not itself tested."""
    v = tag[1:]
    files = {"pyproject.toml": PYPROJECT.format(v=v, deps=deps), "sosforge/meta.py": f'VERSION = "{v}"\n', **files}
    for path, body in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(body)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", tag)
    git(repo, "tag", tag)


def test_quiet_and_shipped_paths():
    """Checks each quiet kind of path beside paths the release or sos-site ships. Covers deploys alone; the version line is covered through decide below."""
    for p in ("design/v0/v0.9.41.md", "tests/test_hooks.py", "tools/release.sh", "tools/hooks/pre-push",
              ".github/workflows/release.yml", ".claude/settings.json", "CLAUDE.md"):
        assert not ships.deploys(p), p
    for p in ("sosforge/cli.py", "recipes/lunar/recipe.toml", "docs/recipes.md", "README.md", "pyproject.toml",
              "requirements-release.txt", "ask.lock.json", "package.json", "LICENSE", "sosforge/README.md"):
        assert ships.deploys(p), p


def test_first_quiet_and_shipped(tmp_path):
    """Checks a first tag ships, a tag changing a scope doc and its version bump doesn't, and the next tag, changing the package, compares with it and ships. Covers decide on a scratch repo; the hook's use of it is tests/test_hooks.py's."""
    git(tmp_path, "init", "-q", "-b", "main")
    version(tmp_path, "v0.1.0", {"sosforge/cli.py": "1\n"})
    assert ships.decide("v0.1.0", tmp_path) == (True, "v0.1.0 has no v* tag before it")
    version(tmp_path, "v0.1.1", {"design/v0/v0.1.1.md": "x\n"})
    assert ships.decide("v0.1.1", tmp_path) == (False, "v0.1.1 changes nothing the release ships since v0.1.0")
    version(tmp_path, "v0.1.2", {"sosforge/cli.py": "2\n"})
    assert ships.decide("v0.1.2", tmp_path) == (True, "v0.1.2 changes sosforge/cli.py since v0.1.1")


def test_a_version_file_changing_more_than_its_version_ships(tmp_path):
    """Checks a tag whose pyproject.toml gains a dependency beside its version bump ships. Covers version_only's refusal of any other changed line."""
    git(tmp_path, "init", "-q", "-b", "main")
    version(tmp_path, "v0.1.0", {})
    version(tmp_path, "v0.1.1", {}, deps='"numpy"')
    assert ships.decide("v0.1.1", tmp_path) == (True, "v0.1.1 changes pyproject.toml since v0.1.0")


def test_an_unknown_tag(tmp_path):
    """Checks a tag git doesn't have ships, saying there is no tag before it. Covers decide's fallback."""
    git(tmp_path, "init", "-q", "-b", "main")
    version(tmp_path, "v0.1.0", {})
    assert ships.decide("v9.9.9", tmp_path) == (True, "v9.9.9 has no v* tag before it")
