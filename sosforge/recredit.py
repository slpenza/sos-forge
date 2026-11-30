"""Rewrite the credits and licence notes in a dataset's built zips to what the code and its recipe give now, and set
their README's as-of line when asked, without rendering (design/v0/v0.9.14.md, v0.9.17.md, v0.9.18.md). Only each
zip's README.md and playlist.sos change; every other file is copied byte for byte, with its zip entry's date and
attributes, so a credit fix doesn't need hours of re-rendering."""
from __future__ import annotations

import copy
import re
import zipfile
from pathlib import Path

from .build import LICENSE_NOTES, license_note
from .package import as_of_paragraph
from .recipe import Recipe, RecipeError
from .bundle import readme_lists
from .sources import aurora, firms, ghsl, overpass, regions, usgs

# Each source's current credit, matched by a phrase its credit line carries before and after a fix. A credit that
# matches none is kept as it is: basemaps, a recipe's own credits, and any source not listed.
CURRENT = (
    ("OpenStreetMap contributors", lambda r: overpass.ATTRIBUTION),
    ("Urban Centre Database", lambda r: ghsl.ATTRIBUTION),
    ("GHS-POP", lambda r: ghsl.POP_ATTRIBUTION),
    ("Fire Information for Resource Management System", lambda r: firms.ATTRIBUTION),
    ("U.S. Geological Survey", lambda r: usgs.ATTRIBUTION),
    ("NOAA Space Weather Prediction Center", lambda r: aurora.ATTRIBUTION),
    (regions.NATURAL_EARTH_CREDIT, lambda r: regions.NATURAL_EARTH_CREDIT),
    (regions.OWID_CREDIT, lambda r: owid_credit(r)),
)
# Each licence note's id, matched by the phrase its README line carries before and after v0.9.17 named the work.
NOTES = (
    ("Contains CC BY-SA 4.0 data", "CC-BY-SA-4.0"),
    ("Contains OpenStreetMap data", "ODbL-1.0"),
)


def owid_credit(recipe: Recipe) -> str | None:
    """Return the credit an owid source gives now when the recipe names its own citation, or None to keep the published line, since the chart's citation would need fetching. Tested by test_recredit.py::test_current_credits_follow_the_code_and_recipe."""
    cites = [l["data"].get("citation") for l in recipe.layers
             if isinstance(l.get("data"), dict) and l["data"].get("type") == "owid"]
    return f"{cites[0]}; {regions.OWID_CREDIT}" if len(cites) == 1 and cites[0] else None


def current_credits(published: list[str], recipe: Recipe) -> list[str]:
    """Return a dataset's credit lines as the code and recipe give them now, in the published order and each once, keeping any line no source matches. Tested by test_recredit.py::test_current_credits_follow_the_code_and_recipe."""
    out = []
    for line in published:
        now = next((fn(recipe) for key, fn in CURRENT if key in line), None)
        out.append(now or line)
    return list(dict.fromkeys(out))


def current_licences(published: list[str], recipe: Recipe) -> list[str]:
    """Return a dataset's licence notes as the code gives them now for the recipe's output, in the published order and each once, keeping any note no licence matches, such as a recipe's own. Tested by test_recredit.py::test_current_licences_name_the_work."""
    out = []
    for line in published:
        now = next((license_note(i, recipe.dataset["output"]) for key, i in NOTES if key in line), None)
        out.append(now or line)
    return list(dict.fromkeys(out))


def published_lists(zips: list[Path]) -> dict[str, list[str]]:
    """Return the credit lines and licence notes every README among a dataset's zips gives, as {credits, licences}, refusing zips whose READMEs disagree or that hold none. Tested by test_recredit.py::test_recredit_rewrites_only_the_credits."""
    found = []
    for zp in zips:
        with zipfile.ZipFile(zp) as z:
            found += [readme_lists(z.read(n).decode()) for n in z.namelist() if n.endswith("/README.md")]
    if not found:
        raise RecipeError("none of these zips holds a README.md to read its credits from")
    if any(f != found[0] for f in found):
        raise RecipeError("these zips' READMEs give different credits or licences; recredit one dataset's zips at a time")
    return found[0]


def bullets(lines: list[str]) -> str:
    """Return lines as a README's bullet list, one "- " line each. Tested through test_recredit.py::test_recredit_rewrites_only_the_credits."""
    return "\n".join(f"- {x}" for x in lines)


def with_as_of(readme: str, as_of: str) -> str:
    """Return a README with the as-of paragraph under its description set to as_of, added when it has none, refusing one whose description isn't followed by the "Science On a Sphere" paragraph or a single as-of paragraph. Tested by test_recredit.py::test_recredit_adds_or_replaces_the_as_of_line."""
    paras = readme.split("\n\n")
    at = [i for i, p in enumerate(paras) if p.startswith("Science On a Sphere ")]
    if len(at) != 1 or at[0] not in (2, 3):
        raise RecipeError("a README's description isn't followed by its Science On a Sphere paragraph, so its as-of "
                          "line has no place")
    return "\n\n".join(paras[:2] + [as_of_paragraph(as_of).rstrip("\n")] + paras[at[0]:])


def check_as_of(recipe: Recipe, as_of: str) -> None:
    """Refuse an as-of line when the recipe gives none, or when it doesn't read as the recipe's as_of template does with its values filled in, so a typo can't reach a published README. Tested by test_recredit.py::test_recredit_adds_or_replaces_the_as_of_line."""
    template = recipe.dataset.get("as_of") or ""
    if not template:
        raise RecipeError(f"recipe {recipe.dataset.get('slug')} has no [dataset] as_of, so its builds write no as-of line")
    shape = "".join(".+?" if part.startswith("{") else re.escape(part)
                    for part in re.split(r"(\{[^{}]*\})", template) if part)
    if not re.fullmatch(shape, as_of.rstrip(".")):
        raise RecipeError(f"{as_of!r} doesn't read as the recipe's as_of, {template!r}")


def recredit_zip(src: Path, dst: Path, old: dict[str, list[str]], new: dict[str, list[str]], as_of: str = "") -> int:
    """Write src to dst with its README's credit list, its README's licence notes when they change, its README's as-of line when as_of is given, and its playlist's Credits sentence changed from old to new, refusing a zip that doesn't carry each old list exactly once, and return how many files changed. Tested by test_recredit.py::test_recredit_rewrites_only_the_credits and test_recredit_adds_or_replaces_the_as_of_line."""
    readme = [(bullets(old["credits"]), bullets(new["credits"]))]
    if old["licences"] != new["licences"]:
        readme.append((bullets(old["licences"]), bullets(new["licences"])))
    swaps = {"/README.md": readme,
             "/playlist.sos": [(f"Credits: {'; '.join(old['credits'])}.", f"Credits: {'; '.join(new['credits'])}.")]}
    changed = 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            pairs = next((v for k, v in swaps.items() if info.filename.endswith(k)), None)
            if pairs:
                text = before = data.decode()
                for a, b in pairs:
                    if text.count(a) != 1:
                        tmp.unlink(missing_ok=True)
                        raise RecipeError(f"{src.name}: {info.filename} doesn't carry the published credits and "
                                          "licences exactly once")
                    text = text.replace(a, b)
                if as_of and info.filename.endswith("/README.md"):
                    text = with_as_of(text, as_of)
                if text != before:
                    data, changed = text.encode(), changed + 1
            zout.writestr(copy.copy(info), data)
    tmp.replace(dst)
    return changed


def recredit(recipe: Recipe, zips: list[Path], out: Path, as_of: str = "") -> tuple[dict, dict, dict[str, int]]:
    """Recredit one dataset's zips into out under the same names, setting each README's as-of line when as_of is given, returning the published {credits, licences}, the current ones and how many files changed in each zip; out must not be where the zips are. Tested by test_recredit.py::test_recredit_rewrites_only_the_credits and test_recredit_adds_or_replaces_the_as_of_line."""
    if any(z.resolve().parent == out.resolve() for z in zips):
        raise RecipeError("write recredited zips to another folder than the published ones")
    if as_of:
        check_as_of(recipe, as_of)
    old = published_lists(zips)
    new = {"credits": current_credits(old["credits"], recipe), "licences": current_licences(old["licences"], recipe)}
    return old, new, {z.name: recredit_zip(z, out / z.name, old, new, as_of) for z in zips}
