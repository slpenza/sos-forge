"""What the scope hook blocks. Run: python3 -m unittest tools/test_scope.py

A commit that changes code must scope a version; a scope doc must not travel
alone; a version folder holds markdown named for its version and nothing else.
Prose, dotfiles and the design canvases are none of the above and pass.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scope import is_code, is_scope, owner_quotes, problems, quotes, release_problem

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
