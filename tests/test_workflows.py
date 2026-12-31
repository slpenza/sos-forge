"""Tests for the GitHub workflows: nothing private reaches a public log, through a plain variable or a deploy (design/v0/v0.7.4.md, v0.8.1.md, v0.8.2.md, v0.9.0.md)."""
from __future__ import annotations

import json
import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
# This repo is public, and GitHub prints every step's environment in its logs, masking only secrets. So, as
# stevenpenza.com's secrets standard (v0.7.19) has it for every public repo, its workflows read no plain variables:
# a public value is written into the workflow, and anything else is a secret.


def uses(text: str, kind: str) -> set[str]:
    """Return the names a workflow reads as `vars.NAME` or `secrets.NAME`, ignoring comment lines. Helper for the tests below; checked by test_uses_ignores_comments."""
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    return set(re.findall(rf"\b{kind}\.([A-Za-z_][A-Za-z0-9_]*)", code))


def test_uses_ignores_comments():
    """Checks the reader finds vars and secrets in expressions and conditions but not in comment lines. Covers uses; it is the helper the other tests rely on."""
    text = "# vars.IN_A_COMMENT\nenv:\n  A: ${{ vars.ONE }}\n  B: ${{ secrets.TWO }}\nif: vars.THREE == 'true'\n"
    assert uses(text, "vars") == {"ONE", "THREE"} and uses(text, "secrets") == {"TWO"}


def test_no_plain_variables():
    """Checks no workflow reads a plain variable outside a comment, and the release reads one secret, PYPI_PUBLISH, which GitHub masks. Covers .github/workflows/*.yml as written; what GitHub prints is not tested here, and the drift check repeats the first half for stevenpenza.com."""
    files = sorted(WORKFLOWS.glob("*.yml"))
    assert files
    for f in files:
        found = uses(f.read_text(), "vars")
        assert not found, f"{f.name} reads {', '.join(sorted(found))} as plain variables: write a public value in, or make it a secret"
    assert uses((WORKFLOWS / "release.yml").read_text(), "secrets") == {"PYPI_PUBLISH"}


def test_nothing_here_deploys():
    """Checks no workflow signs in to AWS or reads a deploy secret, so no public log can show the account, the deployment or its settings; sos.stevenpenza.com deploys from the private sos-site repo. Covers .github/workflows/*.yml as written; sos-site's workflows are tested there."""
    for f in sorted(WORKFLOWS.glob("*.yml")):
        text = f.read_text()
        assert "aws-actions/configure-aws-credentials" not in text and "cdk deploy" not in text, f.name
        assert not uses(text, "secrets") & {"AWS_DEPLOY_ROLE_ARN", "SOS_STATUS_BUCKET", "SOS_SUGGEST_TEST", "ASK_UPLOAD_KEY"}, f.name


ROOT = WORKFLOWS.parents[1]


def test_dependabot_updates_actions_only():
    """Checks dependabot.yml asks for version updates to the workflows' actions alone, monthly, in one group. Covers .github/dependabot.yml as written; that GitHub opens the pull request is not tested here."""
    lines = [line.strip() for line in (ROOT / ".github" / "dependabot.yml").read_text().splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    assert [line for line in lines if line.startswith("- package-ecosystem:")] == ["- package-ecosystem: github-actions"]
    assert "interval: monthly" in lines and 'patterns: ["*"]' in lines


# The two pip commands the release may run (design/v0/v0.9.36.md): the hash-locked file, then this checkout with nothing fetched.
LOCKED_INSTALL = ("python -m pip install --require-hashes -r requirements-release.txt",
                  "python -m pip install --no-deps --no-build-isolation -e .")


def locked() -> dict[str, tuple[str, int]]:
    """Return requirements-release.txt as {normalized name: (pinned version, number of hashes)}. Helper for the lock tests below; its parsing is exercised by them on the real file, not on a fixture."""
    found: dict[str, tuple[str, int]] = {}
    name = None
    for line in (ROOT / "requirements-release.txt").read_text().splitlines():
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)", line)
        if m:
            name = re.sub(r"[-_.]+", "-", m.group(1)).lower()
            found[name] = (m.group(2), 0)
        elif name and "--hash=sha256:" in line:
            found[name] = (found[name][0], found[name][1] + 1)
    return found


def test_release_installs_only_from_the_lock():
    """Checks every pip install the release runs, on GitHub or by hand, is one of the two locked commands, every locked package has a hash, and release.sh builds without isolation. Covers release.yml, tools/release.json, tools/release.sh and requirements-release.txt as written; that pip refuses an unhashed package is pip's, and the release run's install shows it."""
    by_hand = json.loads((ROOT / "tools" / "release.json").read_text())["install"]
    for line in [*(WORKFLOWS / "release.yml").read_text().splitlines(), *by_hand]:
        if line.lstrip().startswith("#"):
            continue
        for command in re.findall(r"python3? -m pip install[^&\n]*", line):
            assert command.strip() in LOCKED_INSTALL, command.strip()
    lock = locked()
    assert lock and all(hashes for _, hashes in lock.values()), [n for n, (_, h) in lock.items() if not h]
    script = [line for line in (ROOT / "tools" / "release.sh").read_text().splitlines() if not line.lstrip().startswith("#")]
    assert all("--no-isolation" in line for line in script if "-m build" in line)


def test_lock_covers_pyproject():
    """Checks requirements-release.txt pins a version of everything pyproject.toml needs to run, test and build that its own specifier allows, plus build. Covers pyproject.toml against the lock, so a changed dependency fails here until tools/pylock.sh is run; transitive packages are pip's to check at install."""
    import tomllib

    from packaging.requirements import Requirement

    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    needs = (project["project"]["dependencies"] + project["project"]["optional-dependencies"]["dev"]
             + project["build-system"]["requires"] + ["build"])
    lock = locked()
    for spec in needs:
        req = Requirement(spec)
        name = re.sub(r"[-_.]+", "-", req.name).lower()
        assert name in lock, f"requirements-release.txt misses {req.name}: run tools/pylock.sh"
        assert req.specifier.contains(lock[name][0], prereleases=True), f"{req.name} {lock[name][0]} is outside {req.specifier}: run tools/pylock.sh"
