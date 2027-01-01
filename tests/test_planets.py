"""Tests for the maps of the planets, Pluto and Ganymede, and their ten recipes (design/v0/v0.9.46.md, design/v0/v0.9.53.md). Nothing here downloads a map: the real ones
are checked by eye when a planet is built."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import fits_file
from sosforge import basemaps, planets
from sosforge.build import BuildOptions, make_context, make_layers
from sosforge.recipe import load_recipe

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune")
OTHERS = ("pluto", "ganymede")            # not planets, so their recipes aren't named as planets


def write_fits(path, img, bitpix=-32):
    """Write a float image as the smallest FITS file read_fits accepts. Helper; not itself tested."""
    cards = [f"SIMPLE  = {'T':>20}", f"BITPIX  = {bitpix:>20} / bits", f"NAXIS   = {2:>20}", f"NAXIS1  = {img.shape[1]:>20}",
             f"NAXIS2  = {img.shape[0]:>20}", "END"]
    path.write_bytes("".join(c.ljust(80) for c in cards).ljust(2880).encode() + img.astype(">f4").tobytes().ljust(2880, b"\0"))
    return path


@pytest.mark.parametrize("name", NAMES + OTHERS)
def test_recipe_validates(name, tmp_path):
    """Checks each planet's, Pluto's and Ganymede's recipe loads with no warnings, is one still picture with nothing drawn on it, has a description short enough to show whole on the site's card, and carries the thanks Hubble's maps ask for when it uses them. Covers their recipe.toml files; their downloads are exercised by real builds."""
    r = load_recipe(ROOT / "recipes" / (name if name in OTHERS else f"planet_{name}"))
    layers = make_layers(make_context(r, BuildOptions(preview=True, build_dir=tmp_path / "b")))
    assert (r.dataset["name"], r.dataset["output"], r.hud["enabled"]) == (name.title(), "texture", False)
    assert len(layers) == 1 and not r.warnings and r.dataset["license"] and len(r.dataset["description"]) <= 180
    assert (name in planets.HUBBLE) == ("NASA/ESA HST Space Telescope, associated with OPAL program" in r.dataset["license"])


def test_every_map_is_pinned_and_credited():
    """Checks every planet's map has a maker and a credit, every file has a fixed size and hash, and docs/data-sources.md carries each credit's source. Covers CREDITS, MAKERS, HUBBLE and the docs; whether a file is still at its address is exercised by real builds."""
    assert set(planets.MAKERS) == set(planets.CREDITS) == {*NAMES, *OTHERS} - {"earth"}
    files = [planets.VENUS, planets.JUPITER, planets.PLUTO, planets.GANYMEDE, *(a for p in planets.HUBBLE.values() for a, _ in p["bands"])]
    assert all(a.size and len(a.sha256) == 64 and a.url.startswith("https://") for a in files) and len({a.filename for a in files}) == 13
    docs = (ROOT / "docs" / "data-sources.md").read_text()
    for name, credit in planets.CREDITS.items():
        assert basemaps.basemap_credit(name) == credit and credit in docs, name


def test_read_fits(tmp_path):
    """Checks a FITS image of floats is read the right way round, and another kind or another file is refused. Covers read_fits; this test is not itself tested."""
    img = np.arange(12, dtype=np.float32).reshape(3, 4)
    assert np.array_equal(planets.read_fits(write_fits(tmp_path / "a.fits", img)), img)
    with pytest.raises(RuntimeError, match="32-bit floats"):
        planets.read_fits(write_fits(tmp_path / "b.fits", img, bitpix=16))
    (tmp_path / "c.fits").write_text("<html>")
    with pytest.raises(RuntimeError, match="not a FITS"):
        planets.read_fits(tmp_path / "c.fits")


def test_fits_parts(tmp_path):
    """Checks every part of a FITS file is read in order, with an image's rows first, a table's columns by name and an empty part as nothing. Covers fits_parts; its refusal of another file is tested by test_read_fits."""
    cube = np.arange(24, dtype=np.uint8).reshape(2, 3, 4)
    table = np.array([(b"2023-12-25", 140.5, 7), (b"2023-12-26", 141.5, 8)], [("when", "S10"), ("cml", "f8"), ("n", "i4")])
    parts = list(planets.fits_parts(fits_file(tmp_path / "a.fits", cube, None, cube[0].astype(np.float64), table)))
    assert np.array_equal(parts[0][1], cube) and parts[1][1].size == 0 and np.array_equal(parts[2][1], cube[0])
    assert len(parts) == 4 and parts[3][0]["XTENSION"] == "BINTABLE" and parts[3][1]["when"][1] == b"2023-12-26"
    assert parts[3][1]["cml"].tolist() == [140.5, 141.5] and parts[3][1]["n"].tolist() == [7, 8]


def test_unseen_parts_become_plain_colour():
    """Checks everything past a seen latitude is one plain colour taken from its edge, what is well inside is untouched, and a strip behind the rings is bridged. Covers fill_unseen; this test is not itself tested."""
    rgb = np.random.default_rng(1).uniform(0.4, 0.6, (180, 360, 3)).astype(np.float32)
    rgb[:40] = 0.0                                          # nothing seen north of 50 N
    rgb[88:92] = 0.0                                        # the rings
    out = planets.fill_unseen(rgb, (50.0, -90.0), (2.0, -2.0))
    assert np.ptp(out[:40], axis=(0, 1)).max() < 1e-5 and abs(out[0, 0].mean() - 0.5) < 0.03
    assert np.array_equal(out[60:86], rgb[60:86]) and np.array_equal(out[100:], rgb[100:])
    assert out[88:92].min() > 0.39


def test_joins_are_evened_out():
    """Checks a slow change of brightness round the planet goes, while a band and a small spot stay. Covers even_out; this test is not itself tested."""
    lon = np.linspace(0, 2 * np.pi, 720, endpoint=False)
    rgb = np.full((360, 720, 3), 0.5, np.float32) * (1 + 0.1 * np.sin(3 * lon))[None, :, None].astype(np.float32)
    rgb[100:140] *= 0.6
    rgb[200:204, 300:304] *= 1.5
    out = planets.even_out(rgb)
    assert np.ptp(out[300, :, 0]) < 0.02 < np.ptp(rgb[300, :, 0])
    assert abs(out[120].mean() / out[300].mean() - 0.6) < 0.02 and out[202, 302, 0] > 1.3 * out[202, 100, 0]


def test_gaps_fill_from_what_surrounds_them():
    """Checks a gap takes a value between its neighbours', everything else is untouched, and a map with no gaps comes back the same. Covers fill_gaps; this test is not itself tested."""
    img = np.full((128, 256), 0.3, np.float32)
    img[:, 128:] = 0.5
    share = np.ones_like(img)
    share[40:60, 110:146] = 0.0
    out = planets.fill_gaps(img * share, share)
    assert np.allclose(out[share > 0], img[share > 0], atol=1e-5)
    assert 0.29 < out[40:60, 110:146].min() and out[40:60, 110:146].max() < 0.51
    assert np.allclose(planets.fill_gaps(img, np.ones_like(img)), img)


def test_gaps_fill_across_the_maps_edge():
    """Checks a gap where the map's two sides meet takes the colour on both, so no seam shows there, and what was seen is untouched. Covers fill_round; this test is not itself tested."""
    rgb = np.full((64, 128, 3), (0.6, 0.4, 0.2), np.float32)
    share = np.ones((64, 128), np.float32)
    share[20:40, :10] = share[20:40, -10:] = 0.0
    rgb[:, 40:80] = 0.05                                    # dark, but far from the gap
    out = planets.fill_round(rgb, share)
    assert np.allclose(out[share > 0], rgb[share > 0], atol=1e-5) and np.allclose(out[30, [0, -1]], (0.6, 0.4, 0.2), atol=0.02)


def test_the_unseen_south_settles_to_one_colour(monkeypatch):
    """Checks a map black in the south is told from what was seen, keeps what was seen, and is one plain colour of its edge at the pole. Covers seen_part and settle, with fill_round between them; how the real maps look is checked by eye."""
    monkeypatch.setattr(planets, "WIDTH", 256)
    img = np.full((512, 1024, 3), (200, 150, 100), np.uint8)
    img[:, :512] = (100, 75, 50)
    img[300:] = 0
    rgb, share = planets.seen_part(img)
    assert rgb.shape == (128, 256, 3) and share[:73].all() and not share[76:].any()
    assert np.allclose(planets.linear_to_srgb(rgb[20, [20, 200]]) * 255, [(100, 75, 50), (200, 150, 100)], atol=0.6)
    out = planets.settle(planets.fill_round(rgb, share), share)
    assert np.array_equal(out[:73], rgb[:73]) and np.ptp(out[-10:], axis=(0, 1)).max() < 1e-5
    assert rgb[20, 20, 0] < out[-1, 0, 0] < rgb[20, 200, 0]
    assert np.array_equal(planets.settle(rgb, np.ones_like(share)), rgb)


def test_tint_keeps_the_brightness():
    """Checks a place takes its colour from how bright it is and stays that bright, between and past the table's steps too. Covers tint; this test is not itself tested."""
    grey = np.float32([[[v] * 3 for v in (0.05, 0.2, 0.3, 0.9)]])
    out = planets.tint(grey, ((0.1, 0.3), ((1.5, 0.9, 0.4), (1.1, 1.0, 0.9))))
    assert np.allclose(planets.luminance(out), grey[..., 0], rtol=1e-3)
    redness = out[0, :, 0] / out[0, :, 2]
    assert redness[0] > redness[1] > redness[2] and np.isclose(redness[2], redness[3], rtol=1e-3)


def test_corners_become_cells():
    """Checks a map with a row on each pole and its first meridian repeated becomes twice as wide as tall, each cell the mean of its corners. Covers corners_to_cells; this test is not itself tested."""
    out = planets.corners_to_cells(np.arange(15).reshape(3, 5))
    assert out.shape == (2, 4) and out[0, 0] == (0 + 1 + 5 + 6) / 4


def test_mars_keeps_its_ice_white():
    """Checks dull ground turns warmer while bright ice keeps its colour. Covers warm; this test is not itself tested."""
    ground, ice = planets.warm(np.float32([[[0.2, 0.15, 0.13], [0.8, 0.8, 0.8]]]))[0]
    assert ground[0] > 0.27 and ground[2] < 0.09 and np.allclose(ice, 0.8)


def test_trek_tiles_join_in_place(monkeypatch, tmp_path):
    """Checks the tiles are asked for once each and joined with row 0 at the north and column 0 at 180 W, and that a page sent instead of a picture is refused. Covers trek_map with stubbed tiles; the real service is exercised by building Mercury or Mars."""
    monkeypatch.setenv("SOSFORGE_CACHE", str(tmp_path))
    asked = []

    def tile(url, **_):
        """Return a flat grey tile whose shade tells its row and column. Helper; not itself tested."""
        asked.append(url)
        row, col = (int(x) for x in url.removesuffix(".jpg").split("/")[-2:])
        return cv2.imencode(".jpg", np.full((256, 256, 3), 20 * row + 4 * col, np.uint8))[1].tobytes()

    monkeypatch.setattr(planets, "http_request", tile)
    out = planets.linear_to_srgb(planets.trek_map("mars")) * 255
    assert out.shape == (2048, 4096, 3) and len(set(asked)) == len(asked) == 128
    assert abs(out[10, 10, 0] - 0) < 3 and abs(out[10, 4000, 0] - 60) < 3 and abs(out[2000, 10, 0] - 140) < 3
    monkeypatch.setattr(planets, "http_request", lambda url, **_: b"<html>")
    with pytest.raises(RuntimeError, match="unusable tile"):
        planets.trek_map("mercury")


def test_a_planet_is_made_once(monkeypatch, tmp_path):
    """Checks a planet's map is made the first time and reused after, keeps its colours through the file, and is refused when it isn't twice as wide as tall. Covers fetch_planet and fetch_basemap's way to it; this test is not itself tested."""
    monkeypatch.setenv("SOSFORGE_CACHE", str(tmp_path))
    made = []
    monkeypatch.setitem(planets.MAKERS, "uranus", lambda refresh: made.append(1) or np.full((8, 16, 3), (0.1, 0.5, 0.7), np.float32))
    path = basemaps.fetch_basemap("uranus", 4096)
    assert basemaps.fetch_basemap("uranus", 1024) == path and len(made) == 1
    assert np.allclose(planets.srgb_to_linear(basemaps.load_rgb(path))[3, 3], (0.1, 0.5, 0.7), atol=1e-3)
    monkeypatch.setitem(planets.MAKERS, "venus", lambda refresh: np.zeros((8, 15, 3), np.float32))
    with pytest.raises(RuntimeError, match="twice as wide"):
        planets.fetch_planet("venus")


def test_a_map_made_another_way_is_not_reused(monkeypatch, tmp_path):
    """Checks raising MADE changes what a planet's layer is cached by, so a build never keeps the old map, while Earth's is left alone. Covers BasemapLayer.inputs; that a changed input rebuilds a layer is tested by test_build.py::test_cache_reused_and_invalidated."""
    def cached_by(name):
        """Return the inputs a planet's one layer is cached by. Helper; not itself tested."""
        return make_layers(make_context(load_recipe(ROOT / "recipes" / f"planet_{name}"), BuildOptions(preview=True, build_dir=tmp_path)))[0].inputs()
    before = {n: cached_by(n) for n in ("saturn", "earth")}
    monkeypatch.setattr(planets, "MADE", planets.MADE + 1)
    assert cached_by("saturn") != before["saturn"] and cached_by("earth") == before["earth"]
