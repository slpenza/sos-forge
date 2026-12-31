"""What git refuses to send or to add: tools/hooks/pre-push, which tests a v* tag before it is pushed, and the repo's own
.gitignore, which keeps Claude Code's local files out (design/v0/v0.9.39.md)."""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "tools" / "hooks" / "pre-push"
ZERO = "0" * 40
# A temporary repo commits without this Mac's git config, the same here and on CI's runner.
TMP_GIT = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd, *args, env=None):
    """Run git in cwd and return its output, stripped. Helper; not itself tested."""
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout.strip()


def repo(path, version="1.2.3", meta=None, released="no"):
    """Make a two-commit repo at path whose pyproject.toml says version, sosforge/meta.py says meta (else version) and tools/by_hand.py answers released, and return (HEAD, first commit). Fixture; not itself tested."""
    (path / "sosforge").mkdir(parents=True)
    (path / "tools").mkdir(exist_ok=True)
    (path / "tools" / "by_hand.py").write_text(f'print("released={released}")\n')
    git(path, "init", "-q", env=TMP_GIT)
    (path / "pyproject.toml").write_text(f'[project]\nname = "t"\nversion = "{version}"\n')
    (path / "sosforge" / "meta.py").write_text(f'VERSION = "{meta or version}"\n')
    git(path, "add", "-A", env=TMP_GIT)
    git(path, "commit", "-qm", "one", env=TMP_GIT)
    first = git(path, "rev-parse", "HEAD", env=TMP_GIT)
    git(path, "commit", "-qm", "two", "--allow-empty", env=TMP_GIT)
    return git(path, "rev-parse", "HEAD", env=TMP_GIT), first


def push(cwd, *refs):
    """Run the hook in cwd with one stdin line per (ref, sha), as git gives it, and return the finished process. Helper; not itself tested."""
    lines = "".join(f"{ref} {sha} {ref} {ZERO}\n" for ref, sha in refs)
    return subprocess.run([str(HOOK), "origin", "url"], cwd=cwd, env=TMP_GIT, input=lines, capture_output=True, text=True)


def test_hook_is_committed_executable():
    """Checks tools/hooks/pre-push is tracked with its executable bit, the form stevenpenza.com's release standard reads. Covers the index as committed; that git runs it on a push is shown by this release's own tag push."""
    assert git(ROOT, "ls-files", "-s", "tools/hooks/pre-push").startswith("100755 ")


def test_a_push_without_a_v_tag_goes_out_unchecked(tmp_path):
    """Checks a branch, a data-* tag and a deleted v* tag pass with nothing printed, though the repo's version matches none of them. Covers which refs the hook picks; the suite it would run is not reached."""
    head, _ = repo(tmp_path)
    done = push(tmp_path, ("refs/heads/main", head), ("refs/tags/data-2026-12", head), ("refs/tags/v9.9.9", ZERO))
    assert (done.returncode, done.stderr) == (0, "")


def test_a_v_tag_is_held_to_head_and_the_version(tmp_path):
    """Checks a v* tag is blocked when it isn't HEAD, when pyproject.toml says another version and when sosforge/meta.py does. Covers the checks before the scope doc; the scope doc, clean tree and suite steps are tools/scope.py's, git's and pytest's, run end to end by this release's own tag push."""
    head, first = repo(tmp_path / "a")
    for sha, tag, says in [(first, "v1.2.3", "is not HEAD"), (head, "v1.2.4", "pyproject.toml")]:
        done = push(tmp_path / "a", (f"refs/tags/{tag}", sha))
        assert done.returncode == 1 and says in done.stderr
    head, _ = repo(tmp_path / "b", meta="1.2.2")
    done = push(tmp_path / "b", ("refs/tags/v1.2.3", head))
    assert done.returncode == 1 and "sosforge/meta.py" in done.stderr


def test_a_v_tag_released_by_hand_passes(tmp_path):
    """Checks a v* tag that tools/by_hand.py says is released passes with nothing printed, though the repo's version isn't its own, and one it can't answer for is blocked. Covers the hook's use of by_hand.py through stand-ins; its own reading of GitHub is stevenpenza.com's tests'."""
    head, _ = repo(tmp_path, released="this")
    done = push(tmp_path, ("refs/tags/v9.9.9", head))
    assert (done.returncode, done.stderr) == (0, "")
    (tmp_path / "tools" / "by_hand.py").write_text("raise SystemExit(1)\n")
    done = push(tmp_path, ("refs/tags/v9.9.9", head))
    assert done.returncode == 1 and "may already be released" in done.stderr


def test_a_v_tag_with_nothing_to_ship_is_refused_before_the_suite(tmp_path):
    """Checks a v* tag at HEAD, at its version, scoped and on a clean tree, is blocked when tools/ships.py says it ships nothing, naming git tag -d, and the suite never starts. Covers the hook's use of ships.py through stand-ins for it and the scope check; ships.py's own reading is tools/test_ships.py's."""
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "scope.py").write_text("")
    (tmp_path / "tools" / "ships.py").write_text('print("deploy=false")\n')
    head, _ = repo(tmp_path)   # commits the stand-ins with its first commit, so the tree is clean
    done = push(tmp_path, ("refs/tags/v1.2.3", head))
    assert done.returncode == 1 and "changes nothing the release ships" in done.stderr and "git tag -d v1.2.3" in done.stderr
    assert "== pre-push:" not in done.stderr


def test_claude_local_files_are_ignored_by_the_repo_itself():
    """Checks the repo's own .gitignore, not a global ignore or .git/info/exclude, keeps out .claude/settings.local.json and .claude/worktrees/. Covers what git check-ignore reports as the matching file; a fresh clone's reading is stevenpenza.com's secrets check."""
    found = subprocess.run(["git", "check-ignore", "-v", "--no-index", ".claude/settings.local.json", ".claude/worktrees/x"],
                           cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    assert len(found) == 2 and all(line.startswith(".gitignore:") for line in found), found
