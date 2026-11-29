"""Rewrite the credits in a dataset's built zips to what the code and its recipe give now, without rendering
(design/v0/v0.9.14.md). Only each zip's README.md and playlist.sos change; every other file is copied byte for byte,
with its zip entry's date and attributes, so a credit fix doesn't need hours of re-rendering."""
from __future__ import annotations

import copy
import zipfile
from pathlib import Path

from .recipe import Recipe, RecipeError
from .site import readme_lists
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


def published_credits(zips: list[Path]) -> list[str]:
    """Return the credit lines every README among a dataset's zips gives, refusing zips whose READMEs disagree or that hold none. Tested by test_recredit.py::test_recredit_rewrites_only_the_credits."""
    found = []
    for zp in zips:
        with zipfile.ZipFile(zp) as z:
            found += [readme_lists(z.read(n).decode())["credits"] for n in z.namelist() if n.endswith("/README.md")]
    if not found:
        raise RecipeError("none of these zips holds a README.md to read its credits from")
    if any(f != found[0] for f in found):
        raise RecipeError("these zips' READMEs give different credits; recredit one dataset's zips at a time")
    return found[0]


def recredit_zip(src: Path, dst: Path, old: list[str], new: list[str]) -> int:
    """Write src to dst with its README's credit list and its playlist's Credits sentence changed from old to new, refusing a zip that doesn't carry old exactly once in each, and return how many files changed. Tested by test_recredit.py::test_recredit_rewrites_only_the_credits."""
    swaps = {"/README.md": ("\n".join(f"- {c}" for c in old), "\n".join(f"- {c}" for c in new)),
             "/playlist.sos": (f"Credits: {'; '.join(old)}.", f"Credits: {'; '.join(new)}.")}
    changed = 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            swap = next((v for k, v in swaps.items() if info.filename.endswith(k)), None)
            if swap:
                text = data.decode()
                if text.count(swap[0]) != 1:
                    tmp.unlink(missing_ok=True)
                    raise RecipeError(f"{src.name}: {info.filename} doesn't carry the published credits exactly once")
                if swap[0] != swap[1]:
                    data, changed = text.replace(swap[0], swap[1]).encode(), changed + 1
            zout.writestr(copy.copy(info), data)
    tmp.replace(dst)
    return changed


def recredit(recipe: Recipe, zips: list[Path], out: Path) -> tuple[list[str], list[str], dict[str, int]]:
    """Recredit one dataset's zips into out under the same names, returning the published credits, the current ones and how many files changed in each zip; out must not be where the zips are. Tested by test_recredit.py::test_recredit_rewrites_only_the_credits."""
    if any(z.resolve().parent == out.resolve() for z in zips):
        raise RecipeError("write recredited zips to another folder than the published ones")
    old = published_credits(zips)
    new = current_credits(old, recipe)
    return old, new, {z.name: recredit_zip(z, out / z.name, old, new) for z in zips}
