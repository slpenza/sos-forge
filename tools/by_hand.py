# release v1.0.1 — shared from stevenpenza.com. Releases a version from this Mac when GitHub Actions can't (design/v0/v0.7.344.md, v0.7.345.md). Copy it byte for byte to tools/by_hand.py; change it only in its home, as a new version.
"""Release a version from this Mac when GitHub Actions is unavailable, with the script GitHub runs.

    python3 tools/by_hand.py rehearse vX.Y.Z                # everything but the deploy, and changes nothing
    python3 tools/by_hand.py release vX.Y.Z                 # test, deploy, record the version, check the site
    python3 tools/by_hand.py release vX.Y.Z --github-down   # the same while GitHub itself doesn't answer
    python3 tools/by_hand.py record                         # send GitHub the releases made while it was down
    python3 tools/by_hand.py check vX.Y.Z                   # released=this, newer or no, for the workflow and the push hook

It works in a new folder holding only the version's commit, deleted at the end, so nothing unfinished in a checkout
ships. A release is recorded as refs/released/vX.Y.Z on GitHub, which is neither a branch nor a tag and starts no
workflow; pushing the version's tag later finds it there and deploys nothing. --access-approved lets CDK make the
access changes it listed, once the owner has approved them; without it CDK stops and lists them.

A rehearsal may name a version that isn't tagged yet, and is then the commit checked out. The script runs with
RELEASE_MODE=rehearse, which ends it at the deploy, showing what that would change. Its AWS sign-in is the deploy
role's narrowed to reading, and it has none for GitHub, so nothing it runs can change either. It names whatever would
stop the real one: a value this Mac lacks, or a version that changes nothing a deploy reads.

tools/release.json says what is the project's own:

    release    the script GitHub runs, tools/release.sh
    profile    the AWS profile it deploys with
    settings   the values it needs, by name; a rehearsal gets them too
    secrets    the ones a rehearsal gets a stand-in for
    optional   the ones it can go without: {"ASK_UPLOAD_KEY": "the help documents aren't sent"}
    env_files  this checkout's ignored files that may hold them, before ~/.config/release.ini
    carry      ignored files the build reads, copied from this checkout
    beside     other checkouts it needs next to it: {"ask-answer": "deploy.json release"} is the tag that key names
    install    what installs its packages, in order
    live       {"https://ads.stevenpenza.com/": 200}: what the site answers once released
    branch     where versions land, when not main
    on_github  why the tag has to be on GitHub first, when it does

~/.config/release.ini holds the values for every project, under [owner/repo] or [DEFAULT]. Python 3.11+, the standard
library alone.
"""
import argparse
import configparser
import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PLAN = "tools/release.json"
VALUES = Path("~/.config/release.ini")
KEYS = {"release": str, "profile": str, "settings": list, "secrets": list, "optional": dict, "env_files": list, "carry": list,
        "beside": dict, "install": list, "live": dict, "branch": str, "on_github": str}
REGION = "us-east-1"
# What this shell may hold that would make the script think it's elsewhere, or sign it in as someone else.
DROP = re.compile(r"^(CI|GITHUB_\w+|GH_TOKEN|TESTED_COMMIT|RELEASE_MODE|GIT_(DIR|WORK_TREE|INDEX_FILE)|AWS_\w+|CDK_REQUIRE_APPROVAL)$")
# All a rehearsal may do in AWS, whatever its deploy role may: read, and take the role CDK looks things up with.
READ = {"Version": "2012-10-17", "Statement": [
    {"Effect": "Allow", "Resource": "*", "Action": ["cloudformation:Describe*", "cloudformation:Get*", "cloudformation:List*",
                                                    "route53:Get*", "route53:List*", "s3:Get*", "s3:List*", "ssm:GetParameter"]},
    {"Effect": "Allow", "Resource": "arn:aws:iam::*:role/cdk-*-lookup-role-*", "Action": "sts:AssumeRole"}]}


class Stop(Exception):
    """Why nothing further happens, printed as the last line. Tested in test_by_hand through every refusal."""


def git(repo, *args, wait=120):
    """One git command's trimmed output in the repo, or None when it fails or takes longer than wait seconds, as when GitHub doesn't answer. Tested in test_by_hand through every command; running out of time isn't."""
    try:
        r = subprocess.run(["git", "-C", str(repo), *map(str, args)], capture_output=True, text=True, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def aws(*args):
    """One AWS command's trimmed output, or None when it fails. Tested in test_by_hand with a stand-in for AWS."""
    r = subprocess.run(["aws", *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def number(tag):
    """A version's number, (0, 7, 344) for v0.7.344, with a 1 after it when a word follows as in v0.40.3-sync, or None for a name that isn't one. Tested in test_by_hand, where v0.1.10 is newer than v0.1.9 and v0.1.1-sync than v0.1.1."""
    m = re.fullmatch(r"v(\d+(?:\.\d+)*)(-[\w-]+)?", tag)
    return (*map(int, m[1].split(".")), *([1] if m[2] else [])) if m else None


def commit_of(repo, ref):
    """The commit a ref names in the repo, or None. Tested in test_by_hand through release and rehearse."""
    return git(repo, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")


def versions(listing):
    """{version: commit} from what ls-remote or for-each-ref lists, an annotated tag as the commit it names. Tested in test_by_hand with annotated tags on the stand-in GitHub."""
    out = {}
    for ref, commit in sorted(line.split()[::-1] for line in listing.splitlines()):   # v1^{} follows v1 and is its commit
        name = ref.removesuffix("^{}").rsplit("/", 1)[-1]
        if number(name):
            out[name] = commit
    return out


def on_github(repo, kind):
    """{version: commit} for the v* refs of a kind, tags or released, on GitHub; one that can't be read stops, since it isn't an empty one. Tested in test_by_hand against a bare repo, and with none there."""
    listing = git(repo, "ls-remote", "origin", f"refs/{kind}/v*")
    if listing is None:
        raise Stop("GitHub can't be read, so whether this version is released isn't known")
    return versions(listing)


def recorded_here(repo):
    """{version: commit} for the releases recorded in this checkout, sent to GitHub or not. Tested in test_by_hand with GitHub gone, then back."""
    return versions(git(repo, "for-each-ref", "--format=%(objectname) %(refname)", "refs/released") or "")


def standing(repo, tag, tags, released):
    """Whether the version was released by hand (this), a newer one is out (newer), or neither (no); a record of another commit stops. Tested in test_by_hand with each answer and a tag remade on another commit."""
    if tag in released:
        if released[tag] != commit_of(repo, f"refs/tags/{tag}"):
            raise Stop(f"{tag} was released by hand from {released[tag][:7]}, and the tag here is another commit")
        return "this"
    return "newer" if any(number(v) > number(tag) for v in {**tags, **released}) else "no"


def read_plan(body):
    """What tools/release.json says, checked: a script, and no key or type it doesn't know. Tested in test_by_hand with a good one, one that isn't JSON, no script, an unknown key and a wrong type."""
    try:
        plan = json.loads(body)
    except ValueError as e:
        raise Stop(f"{PLAN} isn't JSON: {e}")
    if not isinstance(plan, dict) or not plan.get("release"):
        raise Stop(f"{PLAN} names no release script")
    for key, value in plan.items():
        if key not in KEYS:
            raise Stop(f"{PLAN}: {key} is not a setting it takes")
        if not isinstance(value, KEYS[key]):
            raise Stop(f"{PLAN}: {key} is not a {KEYS[key].__name__}")
    return plan


def slug_of(repo):
    """GitHub's owner/name for the repo's origin. Tested in test_by_hand through the values file's section."""
    url = (git(repo, "remote", "get-url", "origin") or "").removesuffix("/").removesuffix(".git")
    return "/".join(re.split(r"[/:]", url)[-2:])


def values(plan, home, slug):
    """{name: value} for every setting, secret and optional one that has a value, from this shell, then the project's own ignored files, then ~/.config/release.ini. Tested in test_by_hand from each source and with a values file other accounts can read."""
    found, path = {}, VALUES.expanduser()
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise Stop(f"other accounts can read {VALUES}: chmod 600 {VALUES}")
        ini = configparser.ConfigParser(interpolation=None)
        ini.optionxform = str
        ini.read(path)
        found.update(ini[slug] if ini.has_section(slug) else ini.defaults())
    for name in reversed(plan.get("env_files", [])):
        for line in (home / name).read_text().splitlines() if (home / name).exists() else []:
            key, eq, value = line.strip().removeprefix("export ").partition("=")
            if eq and value and not key.startswith("#"):
                found[key] = value.strip().strip("\"'")
    names = [*plan.get("settings", []), *plan.get("secrets", []), *plan.get("optional", {})]
    return {n: v for n in names if (v := os.environ.get(n) or found.get(n))}


def lacking(plan, got):
    """What this Mac lacks for a release, in words: values with no source, and an AWS profile that isn't set up. Tested in test_by_hand with a missing setting, a missing secret and a missing profile."""
    places = ", ".join([*plan.get("env_files", []), str(VALUES)])
    out = [f"{n} isn't in {places}" for n in [*plan.get("settings", []), *plan.get("secrets", [])] if n not in got]
    if plan.get("profile") and plan["profile"] not in (aws("configure", "list-profiles") or "").split():
        out.append(f"the AWS profile {plan['profile']} isn't set up here")
    return out


def reader(profile, folder):
    """A rehearsal's AWS sign-in: a file in folder holding that profile alone, with an hour's keys for its role narrowed to READ. Tested in test_by_hand for what is asked of AWS and what the script then sees; what AWS refuses was tried by hand (design/v0/v0.7.344.md)."""
    role, source = (aws("configure", "get", key, "--profile", profile) for key in ("role_arn", "source_profile"))
    got = role and source and aws("sts", "assume-role", "--profile", source, "--role-arn", role, "--role-session-name", "rehearsal",
                                  "--policy", json.dumps(READ), "--output", "json")
    if not got:
        raise Stop(f"AWS gave no sign-in for {profile} that only reads, so there's no rehearsal")
    keys, file = json.loads(got)["Credentials"], folder / "aws"
    file.touch(mode=0o600)
    file.write_text(f"[{profile}]\naws_access_key_id={keys['AccessKeyId']}\naws_secret_access_key={keys['SecretAccessKey']}\n"
                    f"aws_session_token={keys['SessionToken']}\n[profile {profile}]\nregion={REGION}\n")
    return {"AWS_PROFILE": profile, "AWS_CONFIG_FILE": str(file), "AWS_SHARED_CREDENTIALS_FILE": str(file)}


def running(slug, tag):
    """Stops when GitHub is releasing something now or already released this version. Tested in test_by_hand with a run under way, one queued, one that succeeded, one that failed and an API that doesn't answer."""
    r = subprocess.run(["gh", "api", f"repos/{slug}/actions/workflows/release.yml/runs?per_page=30"], capture_output=True, text=True)
    if r.returncode:
        raise Stop("GitHub's list of releases can't be read; if GitHub is down, add --github-down")
    for run in json.loads(r.stdout)["workflow_runs"]:
        if run["status"] != "completed":
            raise Stop(f"GitHub has {run['head_branch']}'s release {run['status']}: let it finish, or gh run cancel {run['id']}")
        if run["head_branch"] == tag and run["conclusion"] == "success":
            raise Stop(f"GitHub already released {tag}: {run['html_url']}")


def may_release(repo, plan, slug, tag, commit, down):
    """Stops unless this version may go out: landed, newest, not released, and not being released by GitHub. Tested in test_by_hand with each reason, and with GitHub gone, when the last fetch stands in for it."""
    branch = plan.get("branch", "main")
    if down and plan.get("on_github"):
        raise Stop(f"this one waits for GitHub: {plan['on_github']}")
    if down:
        tags, released = {}, recorded_here(repo)
    else:
        if git(repo, "fetch", "-q", "--no-tags", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}") is None:
            raise Stop("GitHub can't be read; if it is down, add --github-down")
        tags, released = on_github(repo, "tags"), {**recorded_here(repo), **on_github(repo, "released")}
    within = lambda a, b: git(repo, "merge-base", "--is-ancestor", a, b) is not None  # noqa: E731
    if not within(commit, f"origin/{branch}") and not (down and within(f"origin/{branch}", commit)):
        raise Stop(f"{tag} isn't on GitHub's {branch}: push {branch} first")
    if plan.get("on_github") and tag not in tags:
        raise Stop(f"push {tag} first: {plan['on_github']}")
    where = standing(repo, tag, tags, released)
    if where != "no":
        raise Stop(f"{tag} is already released" if where == "this" else f"a version newer than {tag} is out, so it stays unreleased")
    if not down:
        running(slug, tag)


def clone(source, into, commit, origin):
    """A new checkout of one commit from a local repo, whose origin is GitHub's address, or nowhere, with Git LFS files left as pointers, as on GitHub. Tested in test_by_hand: an unfinished change in the checkout isn't in it, and an LFS file is its pointer."""
    pointers = ("-c", "filter.lfs.process=", "-c", "filter.lfs.smudge=", "-c", "filter.lfs.required=false")
    if git(source, "clone", "-q", "--no-checkout", source, into, wait=None) is None \
            or git(into, *pointers, "checkout", "-q", "--detach", commit, wait=None) is None:
        raise Stop(f"can't copy {commit[:12]} out of {source}")
    git(into, "remote", "set-url", "origin", origin)


def workspace(plan, repo, home, folder, tag, commit, act):
    """The version's own folder in folder, with the ignored files and the other checkouts its build reads, returned as its path. Tested in test_by_hand with a carried file, a carried folder, a checkout beside it at the tag its key names, and one that isn't there."""
    here = folder / slug_of(repo).split("/")[-1]
    clone(home, here, commit, git(repo, "remote", "get-url", "origin") if act == "release" else os.devnull)
    if not commit_of(here, f"refs/tags/{tag}"):
        git(here, "tag", tag, commit)
    for name in plan.get("carry", []):
        if (home / name).is_dir():
            shutil.copytree(home / name, here / name, dirs_exist_ok=True)
        elif (home / name).exists():
            (here / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(home / name, here / name)
        else:
            raise Stop(f"{name} isn't in {home}, and the build reads it")
    for name, pin in plan.get("beside", {}).items():
        file, key = pin.split()
        at = json.loads((here / file).read_text())[key]
        other = commit_of(home.parent / name, f"refs/tags/{at}")
        if not other:
            raise Stop(f"{home.parent / name} has no tag {at}, which {file} names: git -C {home.parent / name} fetch --tags")
        clone(home.parent / name, folder / name, other, os.devnull)
    return here


def shell(line, cwd, env):
    """Whether a command line succeeds in bash, its output shown as it comes. Tested in test_by_hand through an install and the script, each passing and failing."""
    print(f"\n== {line} ==", flush=True)
    return subprocess.run(["bash", "-c", line], cwd=cwd, env=env).returncode == 0


def environment(plan, act, got, signin, approved):
    """What the script sees: this shell without what marks CI, signs in or skips tests, then the mode, the AWS sign-in and the values; a rehearsal gets stand-ins for secrets and for settings with no value, and no optional ones. Tested in test_by_hand with a script that prints it in each mode."""
    env = bare(plan) | {"AWS_REGION": REGION, "AWS_DEFAULT_REGION": REGION, **signin}
    if act == "release":
        return env | got | {"RELEASE_MODE": "by-hand"} | ({"CDK_REQUIRE_APPROVAL": "never"} if approved else {})
    return env | {n: got.get(n, "rehearsal") for n in plan.get("settings", [])} | {n: "rehearsal" for n in plan.get("secrets", [])} \
        | {"RELEASE_MODE": "rehearse", "GH_TOKEN": "rehearsal"}


def bare(plan):
    """This shell's environment without the project's values, a sign-in, or what marks CI, which is all an install gets. Tested in test_by_hand with an install that prints it."""
    named = {*plan.get("settings", []), *plan.get("secrets", []), *plan.get("optional", {})}
    return {k: v for k, v in os.environ.items() if not DROP.match(k) and k not in named}


def record(repo):
    """Sends GitHub every release recorded here that it lacks and returns their names; one it can't take stops. Tested in test_by_hand after a release, after an outage, and with GitHub still gone."""
    there, here = on_github(repo, "released"), recorded_here(repo)
    unsent = sorted((v for v in here if v not in there), key=number)
    # --no-verify: the push hook tests tags, and this is none
    if unsent and git(repo, "push", "-q", "--no-verify", "origin", *(f"refs/released/{v}" for v in unsent)) is None:
        raise Stop(f"GitHub didn't take the record of {', '.join(unsent)}")
    return unsent


def answers(live, tries=6, wait=5):
    """Each address in live that doesn't answer with its status, tried for half a minute. Tested in test_by_hand with a right answer, a wrong one and one that comes right on a second try."""
    wrong = {}
    for attempt in range(tries if live else 0):
        if attempt:
            time.sleep(wait)
        wrong = {}
        for url, want in live.items():
            r = subprocess.run(["curl", "-s", "-o", os.devnull, "-w", "%{http_code}", "--max-time", "20", url], capture_output=True, text=True)
            if r.stdout.strip() != str(want):
                wrong[url] = r.stdout.strip()
        if not wrong:
            break
    return [f"{url} answered {got}, not {live[url]}" for url, got in wrong.items()]


@contextlib.contextmanager
def alone(home):
    """Holds the project's lock for one release or rehearsal, and stops when another has it. Tested in test_by_hand with the lock held, then free."""
    with open(home / ".git" / "release-by-hand.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Stop("another release by hand is running in this project")
        yield


def run(repo, act, tag, down=False, approved=False):
    """Rehearses or releases one version, alone, and returns what is wrong once it's done. Tested in test_by_hand with no version, no tag and no plan, then through every release and rehearsal."""
    if not number(tag):
        raise Stop(f"{tag or 'that'} isn't a version, vX.Y.Z")
    repo = Path(git(repo, "rev-parse", "--show-toplevel"))
    home = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    commit = commit_of(repo, f"refs/tags/{tag}") or (commit_of(repo, "HEAD") if act == "rehearse" else None)
    if not commit:
        raise Stop(f"no tag {tag} here: git tag -a {tag} -m '{tag}: ...'")
    body = git(repo, "show", f"{commit}:{PLAN}")
    if body is None:
        raise Stop(f"{tag} has no {PLAN}, so it can't be released by hand")
    with alone(home):
        return carry_out(read_plan(body), repo, home, act, tag, commit, down, approved)


def carry_out(plan, repo, home, act, tag, commit, down, approved):
    """The release or rehearsal itself: what must hold first, the version's own folder, its packages, its script, the record, then the site. Tested in test_by_hand against a stand-in GitHub, AWS and site: both acts, each refusal, a script that fails and GitHub gone."""
    slug = slug_of(repo)
    if act == "release":
        may_release(repo, plan, slug, tag, commit, down)
    got = values(plan, home, slug)
    wrong = lacking(plan, got)
    if wrong and act == "release":
        raise Stop("; ".join(wrong))
    wrong += [f"{n} isn't here, so {loss}" for n, loss in plan.get("optional", {}).items() if n not in got]
    with tempfile.TemporaryDirectory(prefix="release-") as folder:
        folder = Path(folder).resolve()
        here = workspace(plan, repo, home, folder, tag, commit, act)
        ships = subprocess.run([sys.executable, "tools/ships.py", tag], cwd=here, capture_output=True, text=True)
        if ships.stdout.strip() != "deploy=true":
            idle = f"{tag} has nothing to release: {ships.stderr.strip()}"
            if act == "release":
                raise Stop(idle)
            wrong.append(idle)
        for line in plan.get("install", []):
            if not shell(line, here, bare(plan)):
                raise Stop(f"the packages didn't install, so nothing was released: {line}")
        profile = plan.get("profile")
        signin = {} if not profile else {"AWS_PROFILE": profile} if act == "release" else reader(profile, folder)
        if not shell(plan["release"], here, environment(plan, act, got, signin, approved)):
            raise Stop(f"{plan['release']} stopped, so {tag} isn't recorded as released; part of it may be live. Fix what it names and run this again"
                       if act == "release" else f"{plan['release']} stopped; nothing was changed")
    if act == "release":
        git(repo, "update-ref", f"refs/released/{tag}", commit)
        try:
            if down:
                raise Stop("GitHub has no record of it yet")
            record(repo)
        except Stop as e:
            wrong.append(f"{e}: python3 tools/by_hand.py record, once it answers")
        wrong += answers(plan.get("live", {}))
    return wrong


def main():
    """Runs one command for the repo it's started in; exits 1 naming what stopped it or is still wrong. Tested in test_by_hand as a person, the hook and the workflow run it."""
    p = argparse.ArgumentParser(usage="tools/by_hand.py rehearse|release|check vX.Y.Z [--github-down] [--access-approved], or record")
    p.add_argument("act", choices=("rehearse", "release", "check", "record"))
    p.add_argument("tag", nargs="?", default="")
    p.add_argument("--github-down", action="store_true")
    p.add_argument("--access-approved", action="store_true")
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # so the folder is deleted when it's stopped, too
    try:
        if a.act == "record":
            sent = record(".")
            print(f"sent GitHub {', '.join(sent)}" if sent else "GitHub has every release made here")
        elif a.act == "check":
            print(f"released={standing('.', a.tag, on_github('.', 'tags'), on_github('.', 'released'))}")
        else:
            wrong = run(".", a.act, a.tag, a.github_down, a.access_approved)
            done = f"{a.tag} is released" if a.act == "release" else f"{a.tag} rehearsed; nothing was changed"
            print("\n".join([f"\n{done}{', but:' if wrong else ''}", *(f"  {w}" for w in wrong)]), flush=True)
            sys.exit(1 if wrong else 0)
    except Stop as e:
        print(f"\nSTOPPED: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
