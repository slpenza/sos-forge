"""Tests for rewriting a built dataset's credits, licence notes and as-of line without rendering (design/v0/v0.9.14.md, v0.9.17.md, v0.9.18.md)."""
import zipfile
from types import SimpleNamespace

import pytest

from sosforge import cli, recredit
from sosforge.recipe import RecipeError
from sosforge.sources import firms, ghsl, overpass, regions

OLD_OSM = "© OpenStreetMap contributors (ODbL), via the Overpass API"
OLD_UCDB = ("GHSL Urban Centre Database R2024A, European Commission Joint Research Centre, "
            "doi:10.2905/1a338be6-7eaf-480c-9664-3a8ade88cbcd (CC BY 4.0)")
OLD_POP = ("GHS-POP R2023A, 2025 estimate, European Commission Joint Research Centre, "
           "doi:10.2905/2FF68A52-5B5B-4A22-8F40-C41DA8332CFE (CC BY 4.0)")
OLD_FIRMS = ("NASA Fire Information for Resource Management System (FIRMS, https://www.earthdata.nasa.gov/data/tools/firms), "
             "part of NASA's Earth Science Data and Information System (ESDIS): VIIRS 375 m active fires")
OLD_OWID = ("Riley (2005); Zijdeman et al. (2015); HMD (2025); UN WPP (2024) – with major processing by Our World in Data; "
            "Our World in Data (CC BY 4.0)")
OLD_NOTE = "Contains OpenStreetMap data (ODbL 1.0): this image is a Produced Work; keep '© OpenStreetMap contributors'."
NEW_NOTE = "Contains OpenStreetMap data (ODbL 1.0): this movie is a Produced Work; keep '© OpenStreetMap contributors'."
BASEMAP = "NASA Blue Marble shaded relief and bathymetry, via NASA Global Imagery Browse Services (GIBS), part of NASA's ESDIS"


def recipe_with(citation=None, output="movie", as_of=""):
    """Return a stand-in movie or texture recipe whose one regions layer reads an OWID chart, with or without its own citation and an as_of template. Helper; not itself tested."""
    data = {"type": "owid", "slug": "life-expectancy", **({"citation": citation} if citation else {})}
    return SimpleNamespace(layers=[{"type": "basemap"}, {"type": "regions", "data": data}],
                           dataset={"output": output, "slug": "x", "as_of": as_of})


def test_current_credits_follow_the_code_and_recipe():
    """Checks each published credit becomes its source's current credit, an OWID credit takes the recipe's own citation only when it gives one, and a basemap's or unknown credit is kept, in the published order. Covers current_credits and owid_credit; which sources CURRENT lists is checked against the bundled credits by test_every_bundled_credit_has_a_current_one."""
    old = [BASEMAP, OLD_OSM, OLD_UCDB, OLD_POP, OLD_FIRMS, "A Local Survey", OLD_OWID]
    now = recredit.current_credits(old, recipe_with("UN WPP (2024)"))
    assert now == [BASEMAP, overpass.ATTRIBUTION, ghsl.ATTRIBUTION, ghsl.POP_ATTRIBUTION, firms.ATTRIBUTION,
                   "A Local Survey", f"UN WPP (2024); {regions.OWID_CREDIT}"]
    assert recredit.current_credits(old, recipe_with())[-1] == OLD_OWID
    assert recredit.current_credits(now, recipe_with("UN WPP (2024)")) == now   # a second pass changes nothing


def test_every_bundled_credit_has_a_current_one():
    """Checks every source credit a built zip can carry, before and after this version's fixes, is matched by one of CURRENT's phrases, so recredit can't silently keep a stale source credit. Covers CURRENT against the sources' constants and the published lines; a new source added without a phrase fails here."""
    from sosforge.sources import aurora, usgs
    lines = [OLD_OSM, OLD_UCDB, OLD_POP, OLD_FIRMS, OLD_OWID, overpass.ATTRIBUTION, ghsl.ATTRIBUTION,
             ghsl.POP_ATTRIBUTION, firms.ATTRIBUTION, aurora.ATTRIBUTION, usgs.ATTRIBUTION, regions.NATURAL_EARTH_CREDIT]
    assert [l for l in lines if not any(k in l for k, _ in recredit.CURRENT)] == []
    assert [l for l in lines if sum(k in l for k, _ in recredit.CURRENT) != 1] == []


def test_current_licences_name_the_work():
    """Checks a published OpenStreetMap note names a movie recipe's output a movie and a texture's an image, a recipe's own note is kept, a second pass changes nothing, and every licence note before and after this version matches exactly one of NOTES' phrases. Covers current_licences and NOTES against LICENSE_NOTES; a licence added without a phrase fails here."""
    from sosforge.build import LICENSE_NOTES, license_note
    old = ["Released under CC BY 4.0 by the author.", OLD_NOTE]
    assert recredit.current_licences(old, recipe_with()) == [old[0], NEW_NOTE]
    assert recredit.current_licences(old, recipe_with(output="texture")) == old
    assert recredit.current_licences([NEW_NOTE], recipe_with()) == [NEW_NOTE]
    notes = [OLD_NOTE] + [license_note(i, o) for i in LICENSE_NOTES for o in ("movie", "texture")]
    assert [n for n in notes if sum(k in n for k, _ in recredit.NOTES) != 1] == []
    assert sorted(i for _, i in recredit.NOTES) == sorted(LICENSE_NOTES)


def make_zip(path, folder, credits, readme=True, movie=b"\x00mp4 bytes\xff" * 50, notes=("See credits.",)):
    """Write a dataset zip as bundle does, stored, with a movie, a playlist naming the credits and optionally a README listing them and the licence notes. Helper; not itself tested."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr(zipfile.ZipInfo(f"{folder}/movie.mp4", (2026, 11, 25, 18, 7, 10)), movie)
        z.writestr(zipfile.ZipInfo(f"{folder}/playlist.sos", (2026, 11, 25, 18, 7, 12)),
                   f'name = "X"\ndescription = {{{{ How long people live. Credits: {"; ".join(credits)}. }}}}\n')
        if readme:
            z.writestr(zipfile.ZipInfo(f"{folder}/README.md", (2026, 11, 25, 18, 7, 12)),
                       "# X\n\nHow long people live.\n\nScience On a Sphere movie, 256x128 equirectangular.\n"
                       "Built with sos-forge.\n\n## Credits\n\n" + "".join(f"- {c}\n" for c in credits)
                       + "\n## Licences\n\n" + "".join(f"- {n}\n" for n in notes) + "\n## Settings\n")
    return path


def test_recredit_rewrites_only_the_credits(tmp_path):
    """Checks recredit rewrites the README's credit list and licence notes and the playlist's Credits sentence in every zip, a browser preview without a README included, keeps every other file's bytes and every entry's date, rewrites only the notes when the credits are current, and refuses zips whose READMEs disagree, a zip missing the credits, none with a README, or writing over the published zips. Covers recredit, recredit_zip, bullets and published_lists; real zips are checked by hand (design/v0/v0.9.14.md, v0.9.17.md)."""
    pub = tmp_path / "pub"
    pub.mkdir()
    old = [BASEMAP, OLD_OSM]
    zips = [make_zip(pub / "x_4k.zip", "x", old, notes=[OLD_NOTE]), make_zip(pub / "x_web.zip", "x_web", old, readme=False)]
    got_old, new, changed = recredit.recredit(recipe_with(), zips, tmp_path / "out")
    assert got_old == {"credits": old, "licences": [OLD_NOTE]}
    assert new == {"credits": [BASEMAP, overpass.ATTRIBUTION], "licences": [NEW_NOTE]}
    assert changed == {"x_4k.zip": 2, "x_web.zip": 1}
    readme = zipfile.ZipFile(tmp_path / "out" / "x_4k.zip").read("x/README.md").decode()
    assert f"## Licences\n\n- {NEW_NOTE}\n\n## Settings" in readme and OLD_NOTE not in readme
    for name in ("x_4k.zip", "x_web.zip"):
        with zipfile.ZipFile(pub / name) as a, zipfile.ZipFile(tmp_path / "out" / name) as b:
            assert [i.filename for i in a.infolist()] == [i.filename for i in b.infolist()]
            assert [i.date_time for i in a.infolist()] == [i.date_time for i in b.infolist()]
            assert all(i.compress_type == zipfile.ZIP_STORED for i in b.infolist())
            for n in a.namelist():
                if n.endswith("movie.mp4"):
                    assert a.read(n) == b.read(n)
                else:
                    text = b.read(n).decode()
                    assert OLD_OSM not in text and overpass.ATTRIBUTION in text and BASEMAP in text
    assert "How long people live. Credits: " in (tmp_path / "out" / "x_4k.zip").read_bytes().decode(errors="ignore")
    assert not list((tmp_path / "out").glob("*.part"))

    current = [BASEMAP, overpass.ATTRIBUTION]
    only_notes = make_zip(pub / "n_4k.zip", "n", current, notes=[OLD_NOTE])
    got_old, new, changed = recredit.recredit(recipe_with(), [only_notes], tmp_path / "out_n")
    assert new == {"credits": current, "licences": [NEW_NOTE]} and changed == {"n_4k.zip": 1}
    make_zip(pub / "y_4k.zip", "y", [BASEMAP])
    with pytest.raises(RecipeError, match="different credits"):
        recredit.recredit(recipe_with(), [zips[0], pub / "y_4k.zip"], tmp_path / "out2")
    make_zip(pub / "z_web.zip", "z_web", [BASEMAP], readme=False)
    with pytest.raises(RecipeError, match="exactly once"):
        recredit.recredit(recipe_with(), [zips[0], pub / "z_web.zip"], tmp_path / "out3")
    assert not (tmp_path / "out3" / "z_web.zip").exists()
    with pytest.raises(RecipeError, match="README"):
        recredit.recredit(recipe_with(), [zips[1]], tmp_path / "out4")
    with pytest.raises(RecipeError, match="another folder"):
        recredit.recredit(recipe_with(), zips, pub)


def test_recredit_adds_or_replaces_the_as_of_line(tmp_path):
    """Checks --as-of adds the line under a README's description, replaces it rather than adding a second on a later pass, leaves the playlist and every other file as they were, and refuses a recipe without an as_of, a line that doesn't read as the recipe's template, and a README with no Science On a Sphere paragraph to place it before. Covers with_as_of, check_as_of and recredit's as_of; the five published zips are checked by hand (design/v0/v0.9.18.md)."""
    pub = tmp_path / "pub"
    pub.mkdir()
    current = [BASEMAP, overpass.ATTRIBUTION]
    z = make_zip(pub / "x_4k.zip", "x", current, notes=[NEW_NOTE])
    dated = recipe_with(as_of="Mapped as of {mapped_on.day} {mapped_on:%b %Y}")
    _, _, changed = recredit.recredit(dated, [z], tmp_path / "out", "Mapped as of 22 Nov 2026")
    assert changed == {"x_4k.zip": 1}
    readme = zipfile.ZipFile(tmp_path / "out" / "x_4k.zip").read("x/README.md").decode()
    assert "How long people live.\n\nMapped as of 22 Nov 2026.\n\nScience On a Sphere movie" in readme
    with zipfile.ZipFile(z) as a, zipfile.ZipFile(tmp_path / "out" / "x_4k.zip") as b:
        assert [(i.filename, i.date_time) for i in a.infolist()] == [(i.filename, i.date_time) for i in b.infolist()]
        assert [a.read(n) for n in a.namelist() if not n.endswith("README.md")] == \
               [b.read(n) for n in b.namelist() if not n.endswith("README.md")]
    again = tmp_path / "out" / "x_4k.zip"
    recredit.recredit(dated, [again], tmp_path / "out2", "Mapped as of 23 Dec 2026.")
    twice = zipfile.ZipFile(tmp_path / "out2" / "x_4k.zip").read("x/README.md").decode()
    assert twice == readme.replace("22 Nov", "23 Dec")
    recredit.recredit(dated, [tmp_path / "out2" / "x_4k.zip"], tmp_path / "out3")
    assert zipfile.ZipFile(tmp_path / "out3" / "x_4k.zip").read("x/README.md").decode() == twice
    with pytest.raises(RecipeError, match="has no \\[dataset\\] as_of"):
        recredit.recredit(recipe_with(), [z], tmp_path / "out4", "Mapped as of 22 Nov 2026")
    with pytest.raises(RecipeError, match="doesn't read as"):
        recredit.recredit(dated, [z], tmp_path / "out5", "Maped as of 22 Nov 2026")
    with pytest.raises(RecipeError, match="no place"):
        recredit.with_as_of("# X\n\n## Credits\n", "Mapped as of 22 Nov 2026")


def test_recredit_command_prints_what_changed(tmp_path, capsys, monkeypatch):
    """Checks `sos recredit <slug> <zips> --out` loads the recipe, writes the zips and prints each changed credit and licence note and each zip's count of changed files, and with --as-of prints and writes the README's as-of line. Covers cmd_recredit and its argument parsing against the bundled where_the_world_plays recipe."""
    z = make_zip(tmp_path / "where_the_world_plays_4k.zip", "where_the_world_plays", [BASEMAP, OLD_OSM], notes=[OLD_NOTE])
    monkeypatch.chdir(tmp_path)   # so no .env.local is read
    assert cli.main(["recredit", "where_the_world_plays", str(z), "--out", str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    assert f"credit: {OLD_OSM}\n     -> {overpass.ATTRIBUTION}" in out and "where_the_world_plays_4k.zip: 2 files changed" in out
    assert f"licence: {OLD_NOTE}\n      -> {NEW_NOTE}" in out
    assert cli.main(["recredit", "where_the_world_plays", str(z), "--out", str(tmp_path / "dated"),
                     "--as-of", "Mapped as of 22 Nov 2026"]) == 0
    assert "as of: Mapped as of 22 Nov 2026\n" in capsys.readouterr().out
    readme = zipfile.ZipFile(tmp_path / "dated" / z.name).read("where_the_world_plays/README.md").decode()
    assert "\n\nMapped as of 22 Nov 2026.\n\nScience On a Sphere " in readme
    assert (tmp_path / "out" / z.name).exists()
