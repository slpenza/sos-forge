#!/usr/bin/env python3
"""Whether a staged commit carries the scope doc its code changes need.

Run: python3 -m unittest tools/test_scope.py

A version is scoped as markdown under `design/v<major>/`, committed with the
code it scopes. That used to be a line in CLAUDE.md, which is to say a rule that
held exactly as often as it was remembered; here it is three questions a hook
can answer off the staged paths, one off each new doc's words, one off the code
a commit changes, and one off its branch:

  does a code change carry a scope doc     — the rule
  does a scope doc carry code              — never a scoping-only commit ahead
                                             of the build
  is a NEW scope doc markdown, vX.Y.Z     — not a canvas page, not an HTML
                                             design doc
  does a NEW scope doc quote the owner     — it says what was decided and why,
                                             in its own words
  does a change to sign-in, payments,      — its scope doc says what could be
  uploads or permissions record a review     misused and what stops it
  does work on a branch take a number      — it is scoped by a draft, named and
                                             not numbered, until it lands

What it cannot answer is whether the doc says anything. That part stays a
matter of writing it.

The name rule binds only what is being added. A repo adopting this hook keeps
every doc it already has, under whatever name it already has — the rule moves
forward from here rather than backward over the history.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

# design/v0/v0.15.1.md — the major in the folder name, the version in the file.
SCOPE = re.compile(r"^design/v(\d+)/v(\d+)\.\d+\.\d+\.md$")

# A version's folder, as opposed to a canvas folder (design/dashboard/).
VERSION_DIR = re.compile(r"^design/v\d+/")

# v0.9.48 — a version gets its number when it lands, so work on any other branch than these is scoped by a draft,
# design/draft/<name>.md, which code cites by that path or as draft/<name>. No branch at all is where a worktree lands.
LANDS = {"main", "master", "dev"}
DRAFTS = "design/draft/"
DRAFT = re.compile(r"^design/draft/([a-z0-9]+(?:-[a-z0-9]+)*)\.md$")

# What this repo reflects rather than decides. Prose at the root, and the design
# folder itself — a canvas redrawn or an index regenerated is not a version.
# These two lines are the whole of what differs between repos carrying this file.
DOCS = {"README.md", "TODO.md", "CLAUDE.md", "LICENSE"}
EXEMPT_DIRS = ("design/", "docs/")


def is_scope(path):
    """Whether a path is a well-formed scope doc, folder major and filename agreeing. Tested: good names, wrong extension, mismatched major, a canvas file under a version folder."""
    m = SCOPE.match(path)
    return bool(m) and m.group(1) == m.group(2)


def lands(branch):
    """Whether a commit on this branch, or on none, lands work and so takes a number. Tested: main, dev and no branch do, a named branch doesn't."""
    return branch is None or branch in LANDS


def is_code(path):
    """Whether a staged path is the kind of change a version scopes. Tested: site and infra files count, design folders and root-level prose and dotfiles do not."""
    if path.startswith(EXEMPT_DIRS) or path in DOCS:
        return False
    return not (path.startswith(".") and "/" not in path)


def doc_name(branch):
    """What a new scope doc is called on this branch, as the messages say it. Tested through problems: the draft's name on a branch, the number's where work lands."""
    return "design/v0/vX.Y.Z.md" if lands(branch) else "design/draft/<name>.md"


def problems(paths, added=None, tracked=frozenset(), branch=None, merged=frozenset()):
    """Every reason the staged set fails the scope rule, in the order a committer should read them, with tracked the paths already committed and merged those of a branch being merged in. Tested: each rule alone, the rules together, the empty and docs-only sets that must pass, a grandfathered doc both satisfying the rule and escaping the name check, and a draft and a number each on a branch and where work lands."""
    found = []
    # The name rule applies to what is being written, not to what is already
    # written. A repo with years of design/v0/v0.14.md behind it adopts this
    # hook without a rename: an existing path under a version folder counts as
    # a scope doc whatever it is called, and only a newly added one has to be
    # vX.Y.Z.md. Relaxing the name later is a change to SCOPE and nothing else.
    new = paths if added is None else added
    in_version = [p for p in paths if VERSION_DIR.match(p)]

    malformed = [p for p in in_version if p in new and not is_scope(p)]
    scope = [p for p in in_version if is_scope(p) or p not in new]
    code = [p for p in paths if is_code(p)]
    drafts = [p for p in paths if p.startswith(DRAFTS)]
    early = [p for p in in_version if p in new and is_scope(p) and p not in merged]

    if lands(branch) and drafts:
        found.append(
            "a draft gets its number as it lands. Run "
            "python3 tools/scope.py --land vX.Y.Z with the next number, which "
            "renames it and every line citing it:\n" + "\n".join(f"    {p}" for p in drafts)
        )
    if not lands(branch):
        # One draft scopes every commit of its branch, so a tracked one counts.
        scope += sorted(p for p in {*paths, *tracked} if DRAFT.match(p))
        stray = [p for p in drafts if p in new and not DRAFT.match(p)]
        if stray:
            found.append(
                "a draft is markdown named design/draft/<name>.md, in lower "
                "case with dashes:\n" + "\n".join(f"    {p}" for p in stray)
            )
        if early:
            found.append(
                f"{branch} is a branch, and a version gets its number when it "
                "lands. Name its doc design/draft/<name>.md, and cite it in code "
                "as draft/<name>:\n" + "\n".join(f"    {p}" for p in early)
            )

    if malformed:
        found.append(
            "a new file in a version folder is a scope doc and nothing else — "
            "markdown named vX.Y.Z.md, matching its folder's major:\n"
            + "\n".join(f"    {p}" for p in malformed)
        )
    if code and not scope and not (drafts and lands(branch)):
        found.append(
            "this commit changes code and scopes no version. Write "
            f"{doc_name(branch)} saying what this version decides, and stage "
            "it with:\n" + "\n".join(f"    {p}" for p in code[:10])
            + ("\n    …" if len(code) > 10 else "")
        )
    # Only a doc being WRITTEN can be written ahead of its build. Touching an
    # existing one beside prose or a canvas — a correction, a link, a screen
    # regenerated — is not a scoping commit and must not need code to carry it.
    # Nor does a number given to a draft whose code a plain merge already brought.
    ahead = [p for p in scope if p in new]
    if ahead and not code and not (lands(branch) and any(DRAFT.match(p) for p in tracked)):
        found.append(
            "a scope doc travels with the code it scopes, never as a commit "
            "ahead of the build:\n" + "\n".join(f"    {p}" for p in ahead)
        )
    return found


# v0.9.43 — the owner named, then their words in quotation marks: after a colon, a comma or a bracket, or after a verb
# of saying or asking. A label on a page they own isn't their words, so a possessive counts only before words like "yes".
OWNER_QUOTE = re.compile(
    r"""\b(?:Steve|[Tt]he\ owner)\b(?!['’]s\s(?!(?:own\s)?(?:words|yes|answer|choice|request|reply|pick|question)\b))
        (?:[^.“”"`|\n]|\.(?=\S)|\n(?!\s*\n)){0,140}?
        (?:[:,(]\s*|\b(?:said|says|asked|answered|chose|picked|wrote|replied)\s+|\bask(?:ed|s)\b[^.“”"`|]{0,60}?\b(?:to|for|why)\s+)
        (?P<quote>["“](?=\w)[^"”\n]{0,50})""", re.X)


def is_doc(path):
    """Whether a path is markdown in a version folder or a draft. Tested through owner_quotes: a version's doc and a draft count, a page and a canvas folder do not."""
    return bool(VERSION_DIR.match(path) or path.startswith(DRAFTS)) and path.endswith(".md")


def quotes(text):
    """[(line number, the quote's first words)] for each place a doc's text quotes the owner. Tested: a quote after a colon, a verb, a bracket and a line break, two in one doc, and the owner's choice in plain words, a page's label, a quote of someone else and one in the next paragraph all passing."""
    return [(text.count("\n", 0, m.start("quote")) + 1, m["quote"]) for m in OWNER_QUOTE.finditer(text)]


def owner_quotes(docs):
    """The quotes of the owner in {path: text} of the scope docs a commit adds, as one problem naming each file and line. Tested: two docs in one problem, the same words outside a version folder, and nothing added."""
    hits = [f"    {p}:{n}  {q[:50]}" for p in sorted(docs) if is_doc(p) for n, q in quotes(docs[p])]
    if not hits:
        return []
    return ["a scope doc doesn't quote the owner: say what was decided and why, "
            "in its own words:\n" + "\n".join(hits)]


# v0.9.49 — the changes whose scope doc records a security review, by the words code uses for each.
SECURITY = {
    "sign-in": re.compile(
        r"""(?<!googleapis\.com)/auth/|webauthn|\bverifyToken\b|\bsignin(?:-core|-verify)?\.mjs|HttpLambdaAuthorizer|\bset-cookie\b
            |navigator\.credentials|timingSafeEqual|compare_digest|createHmac|\bhmac\.new\(|\bclient_secret\b""", re.I | re.X),
    "payments": re.compile(
        r"""\bnew\ Stripe\(|["']stripe["']|\bstripe\.\w+\.|\bstripe\.com/|\bstripe[-_](?:secret|webhook|signature|key)
            |checkout[./]sessions|payment_?intent|\bconstructEvent""", re.I | re.X),
    "uploads": re.compile(
        r"""getSignedUrl|presignedPost|\bpresign|\btype\s*=\s*\\?["']file\\?["']|multipart/form-data|\bnew\ FormData\b
            |MultipartUpload|\brequest\.files\b""", re.I | re.X),
    "permissions": re.compile(
        r"""\bPolicyStatement\b|\bManagedPolicy\b|\.grant(?:[A-Z]\w*)?\(|\badd\w*Policy\(|\bAssumeRole|\brole-to-assume\b
            |\bpublicReadAccess\b|\bblockPublicAccess\b|\ballow(?:ed)?Origins\b|Access-Control-Allow|^\s*permissions:
            |["'][a-z][a-z0-9-]+:(?:[A-Z][A-Za-z]+\*?|\*)["']|\bsecrets\.[A-Z_]{3,}""", re.X),
}
# Tests, other people's code, locks, samples, data and prose use these words without changing what anyone can do, and
# these two tools name them all.
UNJUDGED_ENDINGS = (".json", ".md", ".txt", ".svg", ".csv", ".toml")
UNJUDGED = re.compile(
    r"""(?:^|/)(?:docs?|tests?|__tests__|fixtures|vendor|node_modules|help)/|(?:^|/)test_|[._-]test\.|\block\b|\.min\.
        |\.(?:sample|example)\.|^tools/(?:scope|standards)\.py$""", re.X)
# A line longer than this is built or data, not written.
WRITTEN = 2000
# A shared asset is reviewed where it is made, the one repo holding the manifest; anywhere else a copy carries this
# line, which every new version changes.
SHARED_COPY = "shared from stevenpenza.com"
SHARED_MANIFEST = "site/shared/manifest.json"
COMMENT = re.compile(r"\s*(?:#|//|/?\*|<!--)")
# The heading, then something under it before the next one.
REVIEW = re.compile(r"^#{2,6} Security review\b[^\n]*\n\s*(?!#)\S", re.M | re.I)


def touches(path, lines):
    """{kind: the words that named it} for each of sign-in, payments, uploads and permissions the changed lines of one file touch, comments left out. Tested: each kind in the words real changes used, the same words in a test, a lock, data, prose, a comment and a built line, and code naming none."""
    if not is_code(path) or path.endswith(UNJUDGED_ENDINGS) or UNJUDGED.search(path):
        return {}
    found = {}
    for line in lines:
        if len(line) > WRITTEN or COMMENT.match(line):
            continue
        for kind, words in SECURITY.items():
            if kind not in found and (m := words.search(line)):
                found[kind] = m.group(0).strip()
    return found


def risks(changed, made_here):
    """{path: {kind: word}} for each file of a commit, {path: [(sign, number, text)]}, that touches one of the four, a repo's copy of a shared asset left to the repo that makes it. Tested: a file that touches one beside one that doesn't, a copy's new version let be, and the same change where it is made."""
    lines = {p: [text for _, _, text in found] for p, found in sorted(changed.items())}
    return {p: found for p, own in lines.items()
            if (made_here or not any(SHARED_COPY in line for line in own)) and (found := touches(p, own))}


def reviewed(text):
    """Whether a scope doc records a security review: a "Security review" heading with something under it. Tested: one with words, one left empty before the next heading and at the end, and a doc only naming a review."""
    return bool(REVIEW.search(text))


def unreviewed(changed, docs, made_here=False):
    """The files of a commit that touch sign-in, payments, uploads or permissions when none of its scope docs, {path: text}, records a security review, as one problem. Tested: no review, one in either of two docs, a line only removed, a commit touching none, and one with no doc, which the first rule already names."""
    hits = [(p, kind, word) for p, found in risks(changed, made_here).items() for kind, word in found.items()]
    if not hits or not docs or any(reviewed(t) for t in docs.values()):
        return []
    return ["this commit changes sign-in, payments, uploads or permissions, so its "
            'scope doc says what could be misused and what stops it, under "## Security review":\n'
            + "\n".join(f"    {p}  {kind} ({word})" for p, kind, word in hits[:10])
            + ("\n    …" if len(hits) > 10 else "")]


def changed_lines(diff):
    """{path: [(sign, line number, text)]} for each line a zero-context diff adds or removes, a deleted file under its old path. Tested: added and removed lines numbered, a new file, a deleted one, a path with a space, a rename with no change, and a removed line that starts with two dashes."""
    found, path, header, at = {}, None, False, {}
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            path, header = None, True
        elif header and line.startswith(("--- a/", "+++ b/")):
            path = line[6:].rstrip("\t")
        elif line.startswith("@@"):
            m = re.match(r"@@ -(\d+)\S* \+(\d+)", line)
            header, at = False, {"-": int(m.group(1)), "+": int(m.group(2))}
        elif not header and path and line[:1] in at:
            found.setdefault(path, []).append((line[0], at[line[0]], line[1:]))
            at[line[0]] += 1
    return found


def staged_diff(*paths):
    """The index's zero-context diff, whole or of some paths. Tested in a scratch repo through the hook."""
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", "diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--", *paths],
        capture_output=True, check=True,
    ).stdout.decode("utf-8", "replace")


def staged_text(path):
    """What the index holds at path. Not tested: shells out to git, so the scope doc records a run in a scratch repo instead."""
    return subprocess.run(["git", "show", f":{path}"], capture_output=True, text=True, check=True).stdout


# v0.5.0 — what a release tag looks like. Releasing is pushing one.
TAG = re.compile(r"^v(\d+)\.\d+\.\d+$")


def release_problem(tag, tracked):
    """Why a tag cannot be released, or None when the tagged tree holds its scope doc. Tested: a tag with its doc, one without, a doc filed under the wrong major, and names that are not versions."""
    m = TAG.match(tag)
    if not m:
        return f"{tag} is not a version: a release tag is vX.Y.Z"
    doc = f"design/v{m.group(1)}/{tag}.md"
    if doc not in tracked:
        return f"{tag} scopes nothing: {doc} is not in the tagged tree"
    return None


def tracked_at(ref):
    """Every path in the tree at ref, NUL-separated for the same reason as staged(). Not tested: shells out to git."""
    out = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "-z", ref],
        capture_output=True, text=True, check=True,
    ).stdout
    return {p for p in out.split("\0") if p}


def staged(filt="ACMR"):
    """The paths this commit would land, NUL-separated because table names carry spaces and brackets, and a renamed file under its new path as an added one. Tested in a scratch repo through the hook and --land."""
    out = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--no-renames", f"--diff-filter={filt}", "-z"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [p for p in out.split("\0") if p]


def git_out(*args):
    """One git command's output with its last line break off, or None when git refuses it. Tested in a scratch repo through the hook and --land."""
    p = subprocess.run(["git", *args], capture_output=True, text=True)
    return p.stdout.removesuffix("\n") if p.returncode == 0 else None


def current_branch():
    """The branch this commit goes on, the one being rebased while a rebase holds HEAD, or None when there is none. Tested in a scratch repo: main, a branch, one being rebased and a detached HEAD."""
    for state in ("rebase-merge", "rebase-apply"):
        name = Path(git_out("rev-parse", "--git-path", f"{state}/head-name"))
        if name.is_file():
            ref = name.read_text().strip()
            return ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else None
    return git_out("symbolic-ref", "-q", "--short", "HEAD")


def cited_as(text, name, version):
    """A text with each citation of one draft, design/draft/<name> or draft/<name>, turned into the version it landed as. Tested: both forms, a longer name let be, and another folder called draft."""
    major = TAG.match(version).group(1)
    text = re.sub(rf"{DRAFTS}{re.escape(name)}(?![a-z0-9])", f"design/v{major}/{version}", text)
    return re.sub(rf"(?<![\w/-])draft/{re.escape(name)}(?!-?[a-z0-9])", version, text)


def land(version):
    """Gives the drafts in the index one number: their docs become that version's doc, every tracked line citing one cites it, and all of it is staged. Tested in a scratch repo: one draft, two joined, code citing both forms, and each refusal leaving the tree as it was."""
    m = TAG.match(version)
    root = git_out("rev-parse", "--show-toplevel")
    os.chdir(root)
    held = set((git_out("ls-files", "-z") or "").split("\0"))
    # Longest first, so a name that starts with another's isn't taken for it.
    names = sorted((d.group(1) for p in held if (d := DRAFT.match(p))), key=lambda n: (-len(n), n))
    doc = f"design/v{m.group(1)}/{version}.md" if m else None
    citing = [p for p in (git_out("grep", "--cached", "-lzI", "-F", "draft/") or "").split("\0") if p and not Path(p).is_symlink()]
    unstaged = set((git_out("diff", "--name-only", "-z") or "").split("\0"))
    refusal = (f"{version} is not a version: a number is vX.Y.Z" if not m
               else f"{current_branch()} is a branch; merge it first, with git merge --squash, and land it there" if not lands(current_branch())
               else f"no draft is here: {DRAFTS}<name>.md" if not names
               else f"{version} is taken: {doc} is already here" if doc in held
               else f"{min(unstaged & set(citing))} has changes that aren't staged" if unstaged & set(citing)
               else None)
    if refusal:
        print(f"\nBLOCKED: land\n\n  {refusal}\n", file=sys.stderr)
        return 1
    changed = 0
    for p in citing:
        before = after = Path(p).read_bytes().decode("utf-8", "surrogateescape")
        for name in names:
            after = cited_as(after, name, version)
        if after != before:
            Path(p).write_bytes(after.encode("utf-8", "surrogateescape"))
            subprocess.run(["git", "add", "--", p], check=True)
            changed += not p.startswith(DRAFTS)
    Path(doc).parent.mkdir(parents=True, exist_ok=True)
    first, *rest = sorted(names)
    subprocess.run(["git", "mv", f"{DRAFTS}{first}.md", doc], check=True)
    for name in rest:
        more = Path(f"{DRAFTS}{name}.md")
        Path(doc).write_text(Path(doc).read_text().rstrip("\n") + "\n\n" + re.sub(r"\A# ", "## ", more.read_text()))
        subprocess.run(["git", "rm", "-qf", "--", str(more)], check=True)
    subprocess.run(["git", "add", "--", doc], check=True)
    print(f"{doc} is staged, and {changed} other file{'' if changed == 1 else 's'} now cite{'s' if changed == 1 else ''} it"
          + (f". It joins {len(names)} drafts, so read it through" if rest else ""))
    return 0


def main():
    """Report every problem with the staged set and fail if there is one. Tested in a scratch repo: a commit refused and let through on a branch and on main, and the doc each message names."""
    paths = staged()
    added = set(staged("A"))
    branch = current_branch()
    merging = git_out("rev-parse", "-q", "--verify", "MERGE_HEAD")
    try:
        tracked = tracked_at("HEAD")
    except subprocess.CalledProcessError:   # the first commit has no HEAD
        tracked = set()
    found = (problems(paths, added=added, tracked=tracked, branch=branch,
                      merged=tracked_at(merging) if merging else frozenset())
             + owner_quotes({p: staged_text(p) for p in added if is_doc(p)})
             + unreviewed(changed_lines(staged_diff()), {p: staged_text(p) for p in paths if is_doc(p)},
                          Path(SHARED_MANIFEST).is_file()))
    if not found:
        return 0
    print("\nBLOCKED: scope\n", file=sys.stderr)
    for p in found:
        print(f"  {p}\n", file=sys.stderr)
    print(
        "A version is what a change decides; the markdown is where it is "
        "decided.\n\n"
        f"  scope it    write {doc_name(branch)} and stage it in this commit\n"
        "  skip it     GIT_SCOPE_DOC=0 git commit\n",
        file=sys.stderr,
    )
    return 1


def release(tag):
    """Refuse a release tag whose tree does not carry its scope doc. Not tested: the exit code and the message, which deploy.sh and the release workflow read."""
    problem = release_problem(tag, tracked_at(tag))
    if problem:
        print(f"\nBLOCKED: release\n\n  {problem}\n", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--release":
        sys.exit(release(sys.argv[2]))
    if len(sys.argv) == 3 and sys.argv[1] == "--land":
        sys.exit(land(sys.argv[2]))
    sys.exit(main())
