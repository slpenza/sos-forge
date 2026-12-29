"""Tests for the World Magnetic Model source and the Magnetic Field Strength recipe (design/v0/v0.9.45.md). The model's
coefficients and its published test values, both public domain, are in tests/data/wmm2025 as NOAA ships them."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import pytest

from conftest import write_recipe
from sosforge.build import BuildOptions, FrameRenderer, collect_checks, make_context, make_layers, prepare_layers
from sosforge.fetch import Asset
from sosforge.grid import latlon_to_px
from sosforge.recipe import RecipeError, load_recipe
from sosforge.sources import load_source, wmm

DATA = Path(__file__).parent / "data" / "wmm2025"
RECIPE = Path(__file__).resolve().parents[1] / "recipes" / "magnetic_field_strength"
LAND = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"id": "A", "name": "Land"},
        "geometry": {"type": "Polygon", "coordinates": [[[20, 40], [60, 40], [60, 60], [20, 60], [20, 40]]]}}]}


@pytest.fixture
def model(tmp_path, monkeypatch):
    """Serve the coefficients from a local zip shaped like NOAA's instead of downloading them. Fixture; not itself tested."""
    path = tmp_path / "wmm.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.write(DATA / "WMM2025.COF", wmm.MEMBER)
    raw = path.read_bytes()
    monkeypatch.setattr(wmm, "COEFFICIENTS", Asset("wmm", path.as_uri(), "wmm_test.zip", len(raw), hashlib.sha256(raw).hexdigest()))


def test_field_matches_the_published_values():
    """Checks north, east, down and total field against all 100 of the model's published test values, over five years, heights to 100 km and every latitude, to within 0.01 nanotesla. Covers parse_cof, legendre and field_xyz; this test is not itself tested."""
    cof = wmm.parse_cof((DATA / "WMM2025.COF").read_text())
    want = np.loadtxt(DATA / "WMM2025_TestValues.txt")
    assert want.shape == (100, 18) and cof[0] == 2025.0 and len(cof[1]) == 90
    got = np.array([wmm.field_xyz(cof, r[0], r[2], r[3], r[1]) for r in want])
    assert np.abs(got - want[:, 7:10]).max() < 0.01
    assert np.abs(np.linalg.norm(got, axis=1) - want[:, 10]).max() < 0.01
    with pytest.raises(RecipeError, match="coefficient file"):
        wmm.parse_cof("<!DOCTYPE html>\n<p>Not found</p>")


def test_wmm_source_grid(model):
    """Checks the source's grid covers the globe in microtesla, its weakest and strongest places and both magnetic poles are where NOAA publishes them for 2025, another year gives another fingerprint, and a year the model isn't made for is refused. Covers wmm and dip_pole with a stubbed download; the real one is exercised by building magnetic_field_strength."""
    g = load_source({"type": "wmm", "cells_per_degree": 1}, None)
    s = g.stats
    assert g.values.shape == (181, 360) and 21 < g.values.min() < 23 and 66 < g.values.max() < 68
    assert (s["north_pole_lat"], s["north_pole_lon"]) == (pytest.approx(85.762, abs=0.01), pytest.approx(139.298, abs=0.05))
    assert (s["south_pole_lat"], s["south_pole_lon"]) == (pytest.approx(-63.851, abs=0.01), pytest.approx(135.078, abs=0.05))
    assert -30 < s["weakest_lat"] < -20 and -65 < s["weakest_lon"] < -55 and s["field_year"] == 2025 and "NOAA" in g.attribution
    assert load_source({"type": "wmm", "cells_per_degree": 1, "year": 2027}, None).fingerprint != g.fingerprint
    for bad in ({"year": 2031}, {"cells_per_degree": 0}):
        with pytest.raises(RecipeError, match="must be from"):
            load_source({"type": "wmm", **bad}, None)


def test_recipe_validates(tmp_path):
    """Checks the shipped recipe loads with no warnings and makes its three layers without touching the network. Covers recipes/magnetic_field_strength/recipe.toml; its downloads are exercised by real builds."""
    r = load_recipe(RECIPE)
    ctx = make_context(r, BuildOptions(preview=True, build_dir=tmp_path / "b"))
    assert r.dataset["slug"] == "magnetic_field_strength" and not r.warnings
    assert [layer.TYPE for layer in make_layers(ctx)] == ["basemap", "grid", "field_marks"]


def test_marks_sit_on_the_field(tmp_path, model):
    """Checks the marks layer draws the coastline, closes the weak patch's edge round the weakest place and not round Asia, rings that place, labels the patch clear of it, credits the coastlines, and that the recipe's own checks pass. Covers recipes/magnetic_field_strength/recipe.py; its look is checked by eye."""
    toml = ('[dataset]\nname="m"\n[[layers]]\ntype="basemap"\ncolor="#000000"\n[[layers]]\ntype="grid"\n'
            'source={type="wmm",cells_per_degree=1}\ncolormap="#000000"\n[[layers]]\ntype="field_marks"\n'
            'coastlines={type="geojson_regions",path="land.geojson",code="id",name="name",attribution="Test coast"}\n'
            '[hud]\nenabled=false\n')
    files = {"land.geojson": json.dumps(LAND), "recipe.py": (RECIPE / "recipe.py").read_text()}
    ctx = make_context(load_recipe(write_recipe(tmp_path / "r", toml, files)), BuildOptions(width=1024, build_dir=tmp_path / "b"))
    layers = make_layers(ctx)
    prepare_layers(ctx, layers)
    renderer, marks = FrameRenderer(ctx, layers), layers[2]
    lines = np.asarray(marks.lines, np.float32)

    def at(lat, lon, img):
        """Return the brightest value of an image within 2 pixels of a place. Helper; not itself tested."""
        x, y = (int(round(float(v))) for v in latlon_to_px(lat, lon, 1024, 512))
        return float(img[y - 2:y + 3, x - 2:x + 3].max())

    assert at(50, 20, lines) > 0.4 and at(50, 60, lines) > 0.4 and at(50, 40, lines) == 0   # the coast, not the land
    field, (lat, lon) = layers[1]._load().values, marks.places()["weakest"]
    row, col = field[int(lat) + 90], int(lon) + 180
    west = next(c for c in range(col, 0, -1) if row[c] >= 25)
    east = next(c for c in range(col, 360) if row[c] >= 25)
    assert at(lat, west - 180 + 0.5, lines) > 0.9 and at(lat, east - 180 - 0.5, lines) > 0.9 and at(lat, lon, lines) == 0
    frame = renderer.frame(0).max(axis=2)
    (x0, y0), (x1, y1) = (map(int, latlon_to_px(a, b, 1024, 512)) for a, b in ((-46, -26), (-51, -2)))
    label = frame[y0:y1, x0:x1]     # all of it, since where a letter falls depends on the computer's font
    assert at(lat, lon, frame) > 200 and label.min() > 10 and label.max() > 100
    assert marks.credits() == ["Test coast"] and all(c.passed for c in collect_checks(ctx, layers, renderer.frame(0)))
