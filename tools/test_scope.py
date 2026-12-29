"""What the scope hook blocks. Run: python3 -m unittest tools/test_scope.py

A commit that changes code must scope a version; a scope doc must not travel
alone; a version folder holds markdown named for its version and nothing else.
Prose, dotfiles and the design canvases are none of the above and pass.
A commit whose code touches sign-in, payments, uploads or permissions records a
security review. Work on a branch is scoped by a draft, and takes its number as it lands.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scope  # noqa: E402
from scope import cited_as, is_code, is_scope, lands, owner_quotes, problems, quotes, release_problem  # noqa: E402

SCOPE = "design/v0/v0.1.0.md"
CODE = "site/index.html"


class IsScope(unittest.TestCase):
    def test_a_version_named_markdown_is_a_scope_doc(self):
        """The shape the rule asks for: vX.Y.Z.md under the folder of its major. Tested: v0 and a two-digit minor under a non-zero major."""
        self.assertTrue(is_scope("design/v0/v0.15.1.md"))
        self.assertTrue(is_scope("design/v2/v2.0.0.md"))

    def test_an_html_design_doc_is_not(self):
        """The rule names the failure mode it exists to stop, a version scoped as a page. Tested: an HTML doc and a canvas artboard inside a version folder."""
        self.assertFalse(is_scope("design/v0/v0.1.0.html"))
        self.assertFalse(is_scope("design/v0/Main.dc.html"))

    def test_a_mismatched_major_is_not(self):
        """A v1 doc filed under v0 would sort and read wrong wherever versions are listed. Tested: folder and filename majors disagreeing."""
        self.assertFalse(is_scope("design/v0/v1.0.0.md"))

    def test_a_canvas_is_not_a_version_folder(self):
        """Canvases live beside version folders and are not scope docs. Tested: a canvas artboard and its layout file."""
        self.assertFalse(is_scope("design/dashboard/Main.dc.html"))
        self.assertFalse(is_scope("design/dashboard/canvas.json"))


class IsCode(unittest.TestCase):
    def test_the_site_and_the_infra_are_code(self):
        """Anything a version could decide counts, which is most of the tree. Tested: the page, a lambda, a tool and the deploy script."""
        for path in (CODE, "infra/lambda/ask-status.mjs", "tools/index.py", "deploy.sh"):
            self.assertTrue(is_code(path), path)

    def test_prose_and_canvases_and_dotfiles_are_not(self):
        """Editing the map, the canvases or the ignore list is not a version of the site. Tested: each exempt kind, plus a workflow that is not exempt."""
        for path in ("README.md", "TODO.md", "CLAUDE.md", ".gitignore",
                     ".ask-release", "design/dashboard/Main.dc.html", SCOPE):
            self.assertFalse(is_code(path), path)
        self.assertTrue(is_code(".github/workflows/deploy.yml"))


class Problems(unittest.TestCase):
    def test_code_with_a_scope_doc_passes(self):
        """The commit the rule is asking for. Tested: code and its scope doc staged together."""
        self.assertEqual(problems([CODE, SCOPE]), [])

    def test_code_alone_is_blocked(self):
        """The rule itself, and the only check that fires on an ordinary commit. Tested: one code file, no scope doc."""
        found = problems([CODE])
        self.assertEqual(len(found), 1)
        self.assertIn("scopes no version", found[0])
        self.assertIn(CODE, found[0])

    def test_a_scope_doc_alone_is_blocked(self):
        """No scoping-only commit ahead of the build. Tested: a scope doc with nothing to scope."""
        found = problems([SCOPE])
        self.assertEqual(len(found), 1)
        self.assertIn("travels with the code", found[0])

    def test_a_page_in_a_version_folder_is_blocked(self):
        """A version scoped as HTML is the named failure mode, blocked even alongside its code. Tested: an HTML doc under v0 with code staged."""
        found = problems([CODE, "design/v0/v0.1.0.html"])
        self.assertEqual(len(found), 2)
        self.assertIn("a new file in a version folder", found[0])

    def test_prose_only_and_empty_commits_pass(self):
        """A README regeneration or a TODO edit is not a version and must not need one. Tested: docs and canvases alone, and an empty staged set."""
        self.assertEqual(problems(["README.md", "design/dashboard/canvas.json"]), [])
        self.assertEqual(problems([]), [])

    def test_an_existing_two_part_doc_scopes_a_commit(self):
        """ShotVectors and ask-answer scope versions as v0.14.md, and editing one must count. Tested: a tracked two-part doc modified beside code, with nothing added."""
        self.assertEqual(problems([CODE, "design/v0/v0.14.md"], added=set()), [])

    def test_an_existing_doc_is_not_renamed_by_the_hook(self):
        """Adopting the rule cannot make a repo's own history malformed. Tested: a tracked directory-style doc and a two-part doc, neither added, both silent."""
        paths = [CODE, "design/v0/v0.2/notes.md", "design/v0/v0.14.md"]
        self.assertEqual(problems(paths, added=set()), [])

    def test_correcting_an_existing_doc_needs_no_code(self):
        """A typo fixed in v0.14.md beside a redrawn canvas is not a scoping commit. Tested: a tracked scope doc and a canvas file, nothing added, no code."""
        paths = ["design/v0/v0.14.md", "design/dashboard/canvas.json"]
        self.assertEqual(problems(paths, added=set()), [])

    def test_a_new_doc_still_has_to_be_strict(self):
        """The rule moves forward: what is written now is vX.Y.Z.md. Tested: a two-part doc newly added, beside code."""
        new = "design/v0/v0.20.md"
        found = problems([CODE, new], added={new})
        self.assertEqual(len(found), 2)
        self.assertIn("a new file in a version folder", found[0])

    def test_a_long_code_list_is_truncated(self):
        """The message names what is unscoped without printing a whole refactor. Tested: twelve code files, ten listed and an ellipsis."""
        found = problems([f"site/{i}.js" for i in range(12)])
        self.assertIn("…", found[0])
        self.assertNotIn("site/11.js", found[0])



class OwnerQuotes(unittest.TestCase):
    def test_a_quote_of_the_owner_is_found(self):
        """The forms the docs used before v0.7.308. Tested: after a colon with a date, after said, asked, chose and asked to, in a bracket, after the owner's yes, in curly marks, and with a version number on the way."""
        for line in ('Steve, 2026-01-02 at 10:15 EST: "make it blue".',
                     'Steve said "make it blue".',
                     'Steve asked "why is it blue?"',
                     'The owner chose "the blue one" on Monday.',
                     'The owner asked on 2026-01-02 to "make it blue".',
                     'Steve asked for a check (2026-01-02, "yes").',
                     'The owner\'s yes: "prepare v0.1.0".',
                     'Steve: “make it blue”.',
                     'Steve, shown v0.1.0 both ways: "blue".'):
            self.assertEqual(len(quotes(line)), 1, line)

    def test_a_quote_is_named_by_its_line(self):
        """A quote wrapped over a line, then a second one. Tested: the line each opens on and its first words."""
        doc = '# v0.1.0\n\nSteve, 2026-01-02,\nasked again: "make it\nblue".\n\nThe owner said "go".\n'
        self.assertEqual(quotes(doc), [(4, '"make it'), (7, '"go')])

    def test_plain_words_and_labels_pass(self):
        """What a doc may still say. Tested: the owner's choice in plain words, a label on their page, a button they press, a quoted message from a tool, a quote in the next paragraph or sentence, code, and a longer name."""
        for line in ("Steve chose the blue one, since it reads better at night.",
                     'The owner\'s page says "Drifted" beside it.',
                     'The owner presses "Confirm" and the alert goes.',
                     'The hook said "BLOCKED: scope".',
                     'Steve chose blue.\n\nThe page said: "blue".',
                     'Steve chose blue. The page said "blue".',
                     'The owner links appear by the same `data-auth="in"`.',
                     'Stevenson said "blue".'):
            self.assertEqual(quotes(line), [], line)

    def test_only_scope_docs_are_held_to_it(self):
        """Canvases and code may hold what they like. Tested: two docs in one problem naming both, the same words in a page and a canvas folder, and nothing added."""
        said = 'Steve: "make it blue".'
        found = owner_quotes({SCOPE: said, "design/v0/v0.1.1.md": "x\n" + said, CODE: said, "design/dashboard/notes.md": said})
        self.assertEqual(len(found), 1)
        self.assertIn(f"{SCOPE}:1", found[0])
        self.assertIn("design/v0/v0.1.1.md:2", found[0])
        self.assertNotIn(CODE, found[0])
        self.assertNotIn("dashboard", found[0])
        self.assertEqual(owner_quotes({}), [])


class SecurityReview(unittest.TestCase):
    DOC = "design/v0/v0.8.0.md"
    PLAIN = "# v0.8.0\n\nWhat it decides.\n"
    REVIEWED = PLAIN + "\n## Security review\n\nOnly the owner's token reaches it.\n\n## Tested\n"

    def test_each_kind_is_found_in_the_words_code_uses(self):
        """Lines from real changes, one or more a kind. Tested: every line names its kind and no other."""
        for kind, lines in {
            "sign-in": ["'POST /auth/refresh': refresh,", "import { createSignIn } from './shared/signin/signin.mjs';",
                        "if (!timingSafeEqual(a, b)) return null;", "client_id: grant.client_id, client_secret: grant.client_secret,"],
            "payments": ["import Stripe from 'stripe';", "const session = await stripe.checkout.sessions.create({",
                         "const event = constructEvent(body, sig);"],
            "uploads": ['<input id="photo" type="file" accept="image/*">', "return getSignedUrl(s3, command);",
                        "const { url } = await createPresignedPost(s3, {"],
            "permissions": ["fn.addToRolePolicy(new iam.PolicyStatement({", "signingKey.grant(markSignFn, 'kms:Sign');",
                            "table.grantReadWriteData(fn);", "{ actions: ['s3:PutObject'] },", "permissions:", "  allowOrigins: ['*'],"],
        }.items():
            for line in lines:
                self.assertEqual(list(scope.touches("infra/lib/a.ts", [line])), [kind], line)

    def test_words_that_change_nothing_are_let_be(self):
        """The same words where they decide nothing. Tested: a test, a lock, a vendored file, data, an example, prose, a comment, a built line, this file, a log line ending in a colon, an OAuth scope's address, a query string, and a stack line naming Stripe."""
        line = "fn.addToRolePolicy(new iam.PolicyStatement({"
        for path in ("infra/test/a.test.mjs", "tools/test_a.py", "package-lock.json", "site/vendor/a.js", "site/help/index.html",
                     "infra/architecture.hand.json", "pi/config.example.yaml",
                     "README.md", "tools/scope.py", "design/v0/v0.1.0.md"):
            self.assertEqual(scope.touches(path, [line]), {}, path)
        for quiet in (line + "x" * scope.WRITTEN, "// " + line, "  * " + line, "# " + line, "console.warn('drift:', e);", "const a = 'https://www.googleapis.com/auth/gmail.insert';",
                      "const mark = String(event?.queryStringParameters?.mark ?? '');", '<p class="slidestack">Static site, Lambda, Stripe, Pi5</p>'):
            self.assertEqual(scope.touches("infra/lib/a.ts", [quiet]), {}, quiet)

    def test_a_review_is_a_heading_with_words_under_it(self):
        """Docs with and without one. Tested: words under the heading, a heading left empty before the next one and at the end, and a doc that only mentions a review."""
        self.assertTrue(scope.reviewed(self.REVIEWED))
        for doc in (self.PLAIN, self.PLAIN + "## Security review\n\n## Tested\n", self.PLAIN + "## Security review\n", self.PLAIN + "A security review was done.\n"):
            self.assertFalse(scope.reviewed(doc), doc)

    def test_a_commit_without_one_is_blocked(self):
        """A permission changed beside a doc. Tested: blocked naming the file, the kind and the word, a removed line counting too, and passing once either of two docs records a review."""
        for sign in "+-":
            changed = {"infra/lib/a.ts": [(sign, 4, "table.grantReadData(fn);")], self.DOC: [("+", 1, "# v0.8.0")]}
            found = scope.unreviewed(changed, {self.DOC: self.PLAIN})
            self.assertEqual(len(found), 1)
            self.assertIn("    infra/lib/a.ts  permissions (.grantReadData()", found[0])
            self.assertEqual(scope.unreviewed(changed, {self.DOC: self.PLAIN, "design/v0/v0.7.9.md": self.REVIEWED}), [])

    def test_a_shared_asset_is_reviewed_where_it_is_made(self):
        """One change to a shared module's code and header, in a repo that copies it and in the one that makes it. Tested: the copy is let be, the maker's is found, and a file beside the copy still is."""
        copy = {"infra/lambda/a.mjs": [("+", 1, "/* signin v2.0.0 — shared from stevenpenza.com. */"), ("+", 9, "if (!timingSafeEqual(a, b)) return null;")]}
        self.assertEqual(scope.risks(copy, False), {})
        self.assertEqual(scope.risks(copy, True), {"infra/lambda/a.mjs": {"sign-in": "timingSafeEqual"}})
        self.assertEqual(scope.risks({**copy, "infra/b.ts": [("+", 2, "t.grantReadData(f);")], "site/app.js": [("+", 2, "render();")]}, False), {"infra/b.ts": {"permissions": ".grantReadData("}})

    def test_other_commits_need_none(self):
        """Commits the rule has nothing to say about. Tested: code touching none of the four, and a risky change with no doc, which the first rule already blocks."""
        self.assertEqual(scope.unreviewed({"site/app.js": [("+", 1, "render(rows);")]}, {self.DOC: self.PLAIN}), [])
        self.assertEqual(scope.unreviewed({"infra/lib/a.ts": [("+", 4, "table.grantReadData(fn);")]}, {}), [])


class ChangedLines(unittest.TestCase):
    def test_a_diff_is_read_line_by_line(self):
        """A diff with every shape git writes. Tested: numbers on both sides, a new file, a deleted one under its old path, a path with a space, a rename with no change left out, and removed and added lines that look like file headers."""
        diff = "\n".join([
            "diff --git a/a.py b/a.py", "index 1..2 100644", "--- a/a.py", "+++ b/a.py", "@@ -3,2 +3 @@ def f():", "-one", "--- a/two", "+++ b/three",
            "@@ -9,0 +9,2 @@", "+four", "+five",
            "diff --git a/new.py b/new.py", "new file mode 100644", "--- /dev/null", "+++ b/new.py", "@@ -0,0 +1 @@", "+six",
            "diff --git a/old.py b/old.py", "deleted file mode 100644", "--- a/old.py", "+++ /dev/null", "@@ -1 +0,0 @@", "-seven",
            "diff --git a/a b.py b/a b.py", "--- a/a b.py\t", "+++ b/a b.py\t", "@@ -1 +1 @@", "+eight",
            "diff --git a/x.py b/y.py", "similarity index 100%", "rename from x.py", "rename to y.py", ""])
        self.assertEqual(scope.changed_lines(diff), {
            "a.py": [("-", 3, "one"), ("-", 4, "-- a/two"), ("+", 3, "++ b/three"), ("+", 9, "four"), ("+", 10, "five")],
            "new.py": [("+", 1, "six")], "old.py": [("-", 1, "seven")], "a b.py": [("+", 1, "eight")]})


BRANCH = "quiet-lanterns"
DRAFT = "design/draft/quiet-lanterns.md"


class Drafts(unittest.TestCase):
    def test_where_work_lands(self):
        """A number is taken on the branch versions are read from, or with no branch, as a worktree lands. Tested: main, dev, none, and a named branch."""
        self.assertTrue(lands("main") and lands("dev") and lands(None))
        self.assertFalse(lands(BRANCH))

    def test_a_branch_commits_with_a_draft(self):
        """A branch says what it decides without a number, once for all its commits. Tested: a new draft with code, code alone after it, and the draft reworded alone."""
        self.assertEqual(problems([CODE, DRAFT], added={CODE, DRAFT}, branch=BRANCH), [])
        self.assertEqual(problems([CODE], added=set(), tracked={CODE, DRAFT}, branch=BRANCH), [])
        self.assertEqual(problems([DRAFT], added=set(), tracked={CODE, DRAFT}, branch=BRANCH), [])

    def test_a_branch_with_no_draft_is_blocked(self):
        """Code on a branch is still a decision, and a draft is still not written ahead of it. Tested: code alone, naming the draft's path, and a new draft alone."""
        found = problems([CODE], added=set(), tracked={CODE, SCOPE}, branch=BRANCH)
        self.assertEqual(len(found), 1)
        self.assertIn("Write design/draft/<name>.md", found[0])
        found = problems([DRAFT], added={DRAFT}, branch=BRANCH)
        self.assertEqual(len(found), 1)
        self.assertIn("ahead of the build", found[0])

    def test_a_branch_takes_no_number(self):
        """Two branches numbering themselves is how two versions share a number. Tested: a new numbered doc with code on a branch, the same one merged in from main, and a correction to one already there."""
        found = problems([CODE, SCOPE], added={SCOPE}, branch=BRANCH)
        self.assertEqual(len(found), 1)
        self.assertIn("gets its number when it lands", found[0])
        self.assertEqual(problems([CODE, SCOPE], added={SCOPE}, branch=BRANCH, merged={SCOPE}), [])
        self.assertEqual(problems([SCOPE], added=set(), tracked={SCOPE}, branch=BRANCH), [])

    def test_a_draft_does_not_land(self):
        """Main holds versions, so a draft there is told to take its number, and told nothing else. Tested: a draft with code on main and with no branch."""
        for branch in ("main", None):
            found = problems([CODE, DRAFT], added={CODE, DRAFT}, branch=branch)
            self.assertEqual(len(found), 1, branch)
            self.assertIn("--land", found[0])

    def test_a_number_lands_after_a_plain_merge(self):
        """A merge that brought the code leaves only the doc to number. Tested: a new numbered doc alone, with a draft tracked and with none."""
        self.assertEqual(problems([SCOPE], added={SCOPE}, tracked={CODE, DRAFT}, branch="main"), [])
        self.assertEqual(len(problems([SCOPE], added={SCOPE}, tracked={CODE}, branch="main")), 1)

    def test_a_draft_is_named_for_its_work(self):
        """A name --land can't read would stay behind, unnumbered. Tested: a capital, a page and a picture."""
        for bad in ("design/draft/Quiet.md", "design/draft/quiet-lanterns.html", "design/draft/other-shot.png"):
            found = problems([CODE, DRAFT, bad], added={CODE, DRAFT, bad}, branch=BRANCH)
            self.assertEqual(len(found), 1, bad)
            self.assertIn("in lower case with dashes", found[0])

    def test_a_draft_does_not_quote_the_owner_either(self):
        """A draft is the doc that lands, so it is held to the doc's own rules from the start. Tested: the owner's words added to a draft."""
        self.assertEqual(len(owner_quotes({DRAFT: 'Steve said "make it blue".'})), 1)

    def test_a_citation_takes_the_number(self):
        """Code cites a draft by its path or as draft/<name>, and either becomes the version. Tested: both forms, a longer name, and another folder called draft."""
        for before, after in (
            ("(design/draft/quiet-lanterns.md)", "(design/v1/v1.2.3.md)"),
            ("# draft/quiet-lanterns: why", "# v1.2.3: why"),
            ("draft/quiet-lanterns-two", "draft/quiet-lanterns-two"),
            ("mail/draft/quiet-lanterns", "mail/draft/quiet-lanterns"),
        ):
            self.assertEqual(cited_as(before, "quiet-lanterns", "v1.2.3"), after)


class Landing(unittest.TestCase):
    def setUp(self):
        """A scratch repo on main that runs this hook, with one version committed. Not tested itself: every test below stands on it."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        # A push hook running these tests hands git its own repo, so none of that is passed on.
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull,
                    **{f"GIT_{who}_{what}": "test@example.com" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
        self.git("init", "-q", "-b", "main")
        hook = self.repo / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{scope.__file__}"\n')
        hook.chmod(0o755)
        self.commit({"app.py": "one\n", "design/v0/v0.1.0.md": "# v0.1.0\n"})

    def git(self, *args, ok=True):
        """One git command in the scratch repo, failing the test when it doesn't end as expected. Not tested itself."""
        p = subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def commit(self, files, ok=True):
        """Writes and commits these files through the hook. Not tested itself."""
        for p, text in files.items():
            (self.repo / p).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / p).write_text(text)
        self.git("add", "-A")
        return self.git("commit", "-qm", "a change", ok=ok)

    def land(self, version, ok=True):
        """Runs --land in the scratch repo. Not tested itself."""
        p = subprocess.run([sys.executable, scope.__file__, "--land", version], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def files(self):
        """The tracked paths. Not tested itself."""
        return set(self.git("ls-files").split())

    def test_a_branch_takes_its_number_as_it_lands(self):
        """The whole road: a numbered doc refused on a branch, a draft let through, a squash, the number, the commit. Tested: the doc and the code citing it renamed, and main refusing the draft before."""
        self.git("switch", "-qc", BRANCH)
        self.assertIn("gets its number", self.commit({"app.py": "two\n", "design/v0/v0.2.0.md": "# v0.2.0\n"}, ok=False))
        self.git("reset", "-q", "--hard")
        self.commit({"app.py": "two  # draft/quiet-lanterns\n", DRAFT: "# draft/quiet-lanterns: lit\n",
                     "lib.py": "# design/draft/quiet-lanterns.md\n"})
        self.commit({"app.py": "three  # draft/quiet-lanterns\n"})
        self.assertIn("is a branch", self.land("v0.2.0", ok=False))
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--squash", BRANCH)
        self.assertIn("--land", self.git("commit", "-qm", "a change", ok=False))
        self.assertIn("2 other files now cite it", self.land("v0.2.0"))
        self.git("commit", "-qm", "a change")
        self.assertEqual(self.files(), {"app.py", "lib.py", "design/v0/v0.1.0.md", "design/v0/v0.2.0.md"})
        self.assertEqual(self.git("grep", "-h", "v0.2.0"), "three  # v0.2.0\n# v0.2.0: lit\n# design/v0/v0.2.0.md\n")

    def test_drafts_join_in_one_version(self):
        """Two branches aboard one landing are one version with one doc. Tested: both merged with no branch checked out, plainly and with no code citing either."""
        for name in ("quiet", "quiet-lanterns"):
            self.git("switch", "-qc", name, "main")
            self.commit({f"{name}.py": "one\n", f"design/draft/{name}.md": f"# draft/{name}\n\nWhy.\n"})
        self.git("switch", "-q", "--detach", "main")
        self.git("merge", "-q", "--no-ff", "-m", "both", "quiet")
        self.git("merge", "-q", "--no-ff", "-m", "both", "quiet-lanterns")
        self.assertIn("joins 2 drafts", self.land("v0.2.0"))
        self.git("commit", "-qm", "a change")
        self.assertEqual((self.repo / "design/v0/v0.2.0.md").read_text(), "# v0.2.0\n\nWhy.\n\n## v0.2.0\n\nWhy.\n")
        self.assertFalse([p for p in self.files() if p.startswith("design/draft/")])

    def test_a_merge_of_main_keeps_its_numbers(self):
        """A branch that merges main in brings main's numbered docs, which aren't its own. Tested: a merge whose conflict was settled by hand, so the hook runs, then a rebase stopped the same way."""
        self.git("switch", "-qc", BRANCH)
        self.commit({"app.py": "two\n", DRAFT: "# draft/quiet-lanterns\n"})
        self.git("switch", "-q", "main")
        self.commit({"app.py": "three\n", "design/v0/v0.2.0.md": "# v0.2.0\n"})
        self.git("switch", "-q", BRANCH)
        self.git("merge", "-q", "main", ok=False)
        self.commit({"app.py": "four\n"})
        self.assertIn("design/v0/v0.2.0.md", self.files())
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.git("rebase", "-q", "main", ok=False)
        self.commit({"app.py": "four\n"})
        self.assertIn(DRAFT, self.files())

    def test_a_risky_change_needs_its_review(self):
        """A permission added through the hook itself. Tested: refused on main beside a doc with no review and let through once it has one, let through on a branch with no doc staged, and refused as the branch's draft lands until that has one too."""
        risky, review = "table.grantReadData(fn);\n", "\n## Security review\n\nOnly the function reads it.\n"
        self.assertIn("infra/a.ts  permissions (.grantReadData()", self.commit({"infra/a.ts": risky, "design/v0/v0.2.0.md": "# v0.2.0\n"}, ok=False))
        self.commit({"design/v0/v0.2.0.md": "# v0.2.0\n" + review})
        self.git("switch", "-qc", BRANCH)
        self.commit({"app.py": "two\n", DRAFT: "# A reader\n"})
        self.commit({"infra/a.ts": risky * 2})
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--squash", BRANCH)
        self.land("v0.3.0")
        self.assertIn("infra/a.ts  permissions (.grantReadData()", self.git("commit", "-qm", "a change", ok=False))
        self.commit({"design/v0/v0.3.0.md": "# v0.3.0\n" + review})

    def test_a_landing_refused_changes_nothing(self):
        """A number that can't be taken leaves the merge as it was. Tested: no draft, a number in use, one that isn't a version, and a citing file changed since it was staged."""
        self.assertIn("no draft is here", self.land("v0.2.0", ok=False))
        self.git("switch", "-qc", BRANCH)
        self.commit({"app.py": "two  # draft/quiet-lanterns\n", DRAFT: "# draft/quiet-lanterns\n"})
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--squash", BRANCH)
        before = self.git("diff", "--cached")
        self.assertIn("v0.1.0 is taken", self.land("v0.1.0", ok=False))
        self.assertIn("is not a version", self.land("0.2", ok=False))
        (self.repo / "app.py").write_text("unstaged\n")
        self.assertIn("app.py has changes that aren't staged", self.land("v0.2.0", ok=False))
        self.assertEqual(self.git("diff", "--cached"), before)


class Release(unittest.TestCase):
    def test_a_tag_with_its_scope_doc_releases(self):
        """Pushing a version's tag deploys it, so the tagged tree must say what it decides. Tested: v0.5.0 with design/v0/v0.5.0.md present."""
        self.assertIsNone(release_problem("v0.5.0", {"design/v0/v0.5.0.md", CODE}))

    def test_a_tag_without_one_is_refused(self):
        """A tag that scopes nothing would deploy an unexplained change. Tested: the doc absent, and present only under the wrong major."""
        self.assertIn("scopes nothing", release_problem("v0.5.0", {CODE}))
        self.assertIn("scopes nothing", release_problem("v1.0.0", {"design/v0/v1.0.0.md"}))

    def test_a_tag_that_is_not_a_version_is_refused(self):
        """Only vX.Y.Z is a release; anything else pushed as a tag must not deploy. Tested: a two-part name, a suffix, and a word."""
        for tag in ("v0.5", "v0.5.0-rc1", "latest"):
            self.assertIn("not a version", release_problem(tag, {"design/v0/v0.5.0.md"}))


if __name__ == "__main__":
    unittest.main()
