"""Tests for Jupiter's Auroras (design/v0/v0.9.58.md), all on made-up auroras: nothing here downloads Juno's or Webb's files,
and how the real picture looks is checked by eye when it is built."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from conftest import fits_file, write_recipe
from sosforge.build import BuildOptions, FrameRenderer, collect_checks, gather_credits, make_context, make_layers, prepare_layers
from sosforge.recipe import load_recipe

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "recipes" / "jupiter_auroras"
GRID = (200, 1440)                                         # Webb's rows, from 40 N up, and columns, from 360 W down


@pytest.fixture(scope="module")
def auroras():
    """Return the recipe's own module. Fixture; not itself tested."""
    return load_recipe(RECIPE).hooks


def toward(lat, west) -> np.ndarray:
    """Return places as directions from Jupiter's centre: x toward longitude 0, y toward 90 E and z north. Helper; not itself tested."""
    lat, lon = np.radians(lat), -np.radians(west)
    return np.stack(np.broadcast_arrays(np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)), axis=-1)


def near(lat, west, spot, deg) -> np.ndarray:
    """Return which places are within some degrees of a spot's latitude and west longitude. Helper; not itself tested."""
    return toward(lat, west) @ toward(*spot) > np.cos(np.radians(deg))


def juno_file(path, south, spots, deg=1.5) -> Path:
    """Write a made-up map of Juno's with its own latitudes and longitudes, centred on 80 N 180 W or on the south pole, bright at the spots. Helper; not itself tested."""
    up, right = np.mgrid[:801, :801] - 400.0
    up = up if south else up - 100.0
    lat = 90.0 - np.hypot(up, right) / 10.0
    west = np.degrees(np.arctan2(right, -up if south else up)) % 360.0
    lat = -lat if south else lat
    img = np.full((3, 801, 801), 8, np.uint8)               # a faint haze, as the real maps have
    for n, spot in enumerate(spots):
        img[n % 3][near(lat, west, spot, deg)] = 255
    return fits_file(path, img, np.float32(lat), np.float32(west))


def webb_files(folder, overhead, seen=lambda lat, west: np.ones(lat.shape, bool), facings=(180.0,)) -> tuple[list, Path]:
    """Write made-up files of Webb's, one for each longitude it faced, and their grid, from functions giving each place's brightness from overhead and whether it was seen. Helper; not itself tested."""
    j, i = (a.ravel() for a in np.mgrid[:GRID[0], :GRID[1]])
    lat, west, files = 40 + j / 4, 360 - i / 4, []
    for facing in facings:
        square = toward(lat, west) @ toward(3.0, facing)
        img = np.where(seen(lat, west) & (square > 0.02), overhead(lat, west) / np.maximum(square, 0.02), 0)
        when = np.array([(3.0, facing)] * 11, [("dece", "f8"), ("cml", "f8")])
        files.append(fits_file(folder / f"webb_{facing:.0f}.fits", None, np.repeat(np.float32(img)[None], 11, axis=0), when))
    np.savez(folder / "grid.npz", shape=np.array(GRID), iinx=i, jinx=j)
    return files, folder / "grid.npz"


def brightest(img) -> np.ndarray:
    """Return the direction of a whole map's brightest place. Helper; not itself tested."""
    y, x = np.unravel_index(np.argmax(img), img.shape)
    return toward(90 - (y + 0.5) * 180 / img.shape[0], 180 - (x + 0.5) * 360 / img.shape[1])


def test_the_recipe_loads_with_every_file_pinned(tmp_path):
    """Checks the recipe loads with no warnings, is one still picture with nothing written on it, filed beside Jupiter, has a description short enough to show whole on the site's card, and pins every file by size and hash. Covers recipe.toml and Auroras.inputs; the downloads are exercised by real builds."""
    r, jupiter = load_recipe(RECIPE), load_recipe(ROOT / "recipes" / "planet_jupiter")
    layers = make_layers(make_context(r, BuildOptions(preview=True, build_dir=tmp_path)))
    assert not r.warnings and (r.dataset["name"], r.dataset["output"], r.dataset["width"]) == ("Jupiter's Auroras", "texture", 4096)
    assert not r.hud["enabled"] and len(r.dataset["description"]) <= 180
    assert all(r.playlist[k] == jupiter.playlist[k] for k in ("category", "majorcategory", "subcategory"))
    assert [l.TYPE for l in layers] == ["basemap", "auroras"] and layers[0].opts["name"] == "jupiter" and layers[0].opts["brightness"] < 0.5
    assert all(a.size and len(a.sha256) == 64 and a.url.startswith("https://") for a in r.assets.values())
    assert sorted(layers[1].inputs().values()) == sorted(a.sha256 for a in r.assets.values())


@pytest.mark.parametrize("spot", [(66.0, 205.0), (81.0, 130.0), (84.0, 60.0)])
def test_a_spot_lands_where_it_should(auroras, tmp_path, spot):
    """Checks a made-up spot at a known latitude and west longitude lands within half a degree of there on the whole map, and not where a mirrored map would put it, for Juno's north, Juno's south and Webb. Covers polar_pixels, on_map, juno_strength, from_above and webb_strength; the real files' own latitudes are checked by every build."""
    lat, west = spot
    north = auroras.on_map(auroras.juno_strength(juno_file(tmp_path / "n.fit", False, [spot])), auroras.JUNO_POLES[0], auroras.JUNO_SCALE)
    south = auroras.on_map(auroras.juno_strength(juno_file(tmp_path / "s.fit", True, [(-lat, west)])), auroras.JUNO_POLES[1], auroras.JUNO_SCALE, True)
    files, grid = webb_files(tmp_path, lambda la, we: 200.0 + 1200.0 * near(la, we, spot, 1.5), facings=(west,))
    found = {"north": (north, spot), "south": (south, (-lat, west))}
    if lat < 80:                                            # nearer the pole Webb sees too much aslant to place a spot
        found["webb"] = (auroras.on_map(auroras.webb_strength(files, grid), auroras.VIEW_POLE, auroras.VIEW_SCALE), spot)
    y, x = np.mgrid[:2048, :4096]
    for name, (img, (la, we)) in found.items():
        bright = img > 0.5 * img.max()
        places = toward(90 - (y[bright] + 0.5) * 180 / 2048, 180 - (x[bright] + 0.5) * 360 / 4096)
        weight = np.cos(np.radians(90 - (y[bright] + 0.5) * 180 / 2048))
        middle = (places * weight[:, None]).sum(axis=0)
        assert np.degrees(np.arccos(np.clip(middle @ toward(la, we) / np.linalg.norm(middle), -1, 1))) < 0.5, name
        assert brightest(img) @ toward(la, -we) < np.cos(np.radians(2.5)), name
        assert not img[:1024 if la < 0 else 0].any() and not img[1024 if la > 0 else 2048:].any(), name


def test_the_ring_survives_and_edges_fade(auroras, tmp_path):
    """Checks a thin, dim ring keeps its light all the way round while the haze under it goes, a small hole fills without a mark, and the light fades to nothing by the edge of what Webb saw, with no step where two files meet. Covers webb_average, blur and webb_strength; how the real joins look is checked by eye."""
    def overhead(lat, west):
        """Return a dim ring 8 degrees round 65 N 180 W over haze. Helper; not itself tested."""
        away = np.degrees(np.arccos(np.clip(toward(lat, west) @ toward(65, 180), -1, 1)))
        return np.where(np.abs(away - 8) < 1, 700.0, 250.0)

    def at(view, lat, west):
        """Return the strength at a place in a view from above the pole. Helper; not itself tested."""
        x, y = auroras.polar_pixels(np.float64(lat), west, auroras.VIEW_POLE, auroras.VIEW_SCALE)
        return view[np.int32(np.round(y)), np.int32(np.round(x))]

    files, grid = webb_files(tmp_path / "ring", overhead)
    view = auroras.webb_strength(files, grid)
    assert at(view, 57, 180) > 0.2 and at(view, 73, 180) > 0.2 and at(view, 65, 198.9) > 0.2 and at(view, 65, 161.1) > 0.2
    assert at(view, 65, 180) == 0 and at(view, 50, 220) == 0

    hole = lambda lat, west: ~near(lat, west, (65, 180), 0.2) & (np.abs(west - 180) < 50) & (lat > 48)
    files, grid = webb_files(tmp_path / "flat", lambda lat, west: np.full(lat.shape, 1000.0), hole, facings=(165.0, 195.0))
    view = auroras.webb_strength(files, grid)
    inside = at(view, 65, np.arange(160, 201, 1.0))
    assert inside.min() > 0.4 and np.ptp(inside) < 0.02        # the hole, and where one file gives way to the other
    edge = at(view, np.arange(48.0, 62.0, 0.25), 180.0)
    assert edge[0] < 0.01 and np.abs(np.diff(edge)).max() < 0.05 and edge[-1] > 0.4
    assert at(view, 65, 128) == 0 and at(view, 89, 0) < 0.05


def test_only_the_auroras_change_the_clouds(auroras, tmp_path):
    """Checks a whole build leaves every place away from the auroras exactly as the clouds were, turns Juno's violet and Webb's gold, passes its own checks, and fails them when Webb's aurora is elsewhere. Covers the Auroras layer, paint, centre, juno_misplaced and the checks; the real colours are checked by eye."""
    north, south, gold = (70.0, 185.0), (-82.0, 30.0), (68.0, 178.0)
    files = {"n": juno_file(tmp_path / "n.fit", False, [north], 6), "s": juno_file(tmp_path / "s.fit", True, [south], 6)}
    files["w"], files["g"] = webb_files(tmp_path, lambda la, we: 200.0 + 900.0 * near(la, we, gold, 3))[0][0], tmp_path / "grid.npz"

    def build(name, **changed):
        """Build the made-up dataset at 1024 pixels and return its frame, the clouds alone and its checks. Helper; not itself tested."""
        toml = "".join(f'[assets.{k}]\nurl="{v.as_uri()}"\nfilename="{name}_{k}"\n' for k, v in {**files, **changed}.items())
        toml = ('[dataset]\nname="a"\n' + toml + '[[layers]]\ntype="basemap"\ncolor="#50483c"\n[[layers]]\ntype="auroras"\n'
                'juno=["n","s"]\nwebb=["w"]\nwebb_grid="g"\n[hud]\nenabled=false\n')
        folder = write_recipe(tmp_path / name, toml, {"recipe.py": (RECIPE / "recipe.py").read_text()})
        ctx = make_context(load_recipe(folder), BuildOptions(width=1024, build_dir=tmp_path / f"{name}_build"))
        layers = make_layers(ctx)
        prepare_layers(ctx, layers)
        frame = FrameRenderer(ctx, layers).frame(0)
        return frame, {c.name: c.passed for c in collect_checks(ctx, layers, frame)}

    frame, passed = build("a")
    assert len(passed) >= 4 and all(passed.values())
    lat, west = 90 - (np.arange(512)[:, None] + 0.5) * 180 / 512, 180 - (np.arange(1024)[None] + 0.5) * 360 / 1024
    away = ~(near(lat, west, north, 7.5) | near(lat, west, south, 7.5) | near(lat, west, gold, 7.5))
    assert (frame[away] == (0x50, 0x48, 0x3C)).all() and away.mean() > 0.8

    def colour(spot):
        """Return the red, green and blue at a place. Helper; not itself tested."""
        return frame[int((90 - spot[0]) / 180 * 512), int((180 - spot[1]) % 360 / 360 * 1024)].astype(int)

    violet, gilt = colour((-82.0, 30.0)), colour(gold)
    assert violet[2] > violet[0] > violet[1] and violet[2] > 150 and gilt[0] > gilt[1] > gilt[2] and gilt[0] > 150

    moved = webb_files(tmp_path / "moved", lambda la, we: 200.0 + 900.0 * near(la, we, (60.0, 230.0), 3), facings=(230.0,))[0][0]
    assert not build("b", w=moved)[1]["Webb's northern aurora lies on Juno's"]
    assert auroras.juno_misplaced(files["n"], auroras.JUNO_POLES[1]) > 50


def test_the_credits_name_every_source(tmp_path):
    """Checks the README's credits name Cassini, Juno and Webb, its licence note names CC BY 4.0 and what was changed, and docs/data-sources.md carries both new credits. Covers Auroras.credits, the licence line and the docs; the terms themselves were read at each source."""
    r = load_recipe(RECIPE)
    credits, notes = gather_credits(r, make_layers(make_context(r, BuildOptions(preview=True, build_dir=tmp_path))))
    docs = (ROOT / "docs" / "data-sources.md").read_text()
    assert len(credits) == 3 and all(c in docs for c in credits)
    assert all(any(name in c for c in credits) for name in ("Cassini", "Juno", "James Webb", "10.25392/leicester.data.c.7428289"))
    assert "CC BY 4.0" in notes[0] and "averaged" in notes[0] and "gold" in notes[0]


def test_the_tilt_shows_both_auroras():
    """Checks the playlist's tilt keeps north up and leans the whole northern aurora to one side and the southern one to the other, by the order and axes NOAA's manuals give and by those of sos-site's simulator. Covers [playlist] in recipe.toml; a real sphere isn't tested."""
    playlist = load_recipe(RECIPE).playlist
    tilt = {axis: float(playlist.get(f"tilt{axis}", 0)) for axis in "xyz"}

    def turned(order, axes):
        """Return where up, the northern aurora's middle and the southern one's go, as x toward longitude 0, y toward 90 E and z up, when turned about the named axes in turn. Helper; not itself tested."""
        places = np.stack([toward(90, 0), toward(74, 182), toward(-82, 34)], axis=1)
        for name in order:
            a, b = (k for k in range(3) if k != axes[name])
            (c, s), sign = (f(np.radians(tilt[name])) for f in (np.cos, np.sin)), -1 if axes[name] == 1 else 1
            places[[a, b]] = c * places[a] - sign * s * places[b], sign * s * places[a] + c * places[b]
        return places.T

    for how, order, axes in (("sphere", "yxz", {"x": 0, "y": 1, "z": 2}), ("simulator", "xyz", {"x": 1, "y": 2, "z": 0})):
        up, north, south = turned(order, axes)
        height = [np.degrees(np.arcsin(v[2])) for v in (up, north, south)]
        assert 25 < height[0] < 60 and 15 < height[1] < 55 and -50 < height[2] < -15, (how, height)
        assert north[:2] @ south[:2] < 0, how
