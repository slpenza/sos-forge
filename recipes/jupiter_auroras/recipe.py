"""Jupiter's auroras over its dimmed clouds: Juno's average ultraviolet rings at both poles in violet, and the Webb
telescope's infrared picture of the northern one in gold (design/v0/v0.9.58.md).

Each source is a view from straight above a pole, or is turned into one, since a map of latitudes and longitudes is
stretched there. In it, distance is degrees from the pole and angle is west longitude. Jupiter's longitudes run west, so a
place at west longitude L is at longitude -L on the map.
"""
from __future__ import annotations

import cv2
import numpy as np

from sosforge import Check, Layer, register_layer
from sosforge.grid import resample_equirect
from sosforge.layers.points import smoothstep
from sosforge.planets import WIDTH, fits_parts
from sosforge.recipe import REQUIRED

JUNO_CREDIT = ("NASA/JPL-Caltech/SwRI, Juno Ultraviolet Spectrograph average auroral maps, 2016 to 2025: B. Trantham (2022), "
               "Juno J UVS Derived Data Record V1.0, JNO-J-UVS-5-DDR-V1.0, NASA Planetary Data System")
WEBB_CREDIT = ("NASA/ESA/CSA James Webb Space Telescope and J. D. Nichols et al. (2025), Dynamic infrared aurora on Jupiter, "
               "doi:10.1038/s41467-025-58984-z, data doi:10.25392/leicester.data.c.7428289 (CC BY 4.0), averaged, smoothed "
               "and coloured gold by sos-forge")
JUNO_SCALE = 10.0                         # pixels a degree
JUNO_POLES = ((400.0, 500.0), (400.0, 400.0))   # column and row of the north and south poles, each in its own file
JUNO_FLOOR = 0.06                         # the faint haze of the whole map, as a share of its brightest
WEBB_SOUTH, WEBB_CELLS = 40.0, 4          # Webb's grid starts at 40 N and has four cells a degree
WEBB_EVERY = 10                           # one picture in ten of the 86 or 200 in each file
WEBB_RANGE = (330.0, 1750.0)              # a higher floor rubs out most of the ring
VIEW, VIEW_REACH = 1601, 45.0             # the view from above the pole that Webb's files are joined in: its size and degrees
VIEW_SCALE, VIEW_POLE = (VIEW - 1) / 2 / VIEW_REACH, ((VIEW - 1) / 2,) * 2
EDGE_DEG = 6.0                            # how gently one of Webb's files gives way to the next, or to nothing
VIOLET = np.float32((0.42, 0.30, 1.0))


def polar_pixels(lat, west, pole: tuple[float, float], scale: float) -> tuple[np.ndarray, np.ndarray]:
    """Return the column and row of places, by latitude and west longitude, in a view from above their pole, rows running up for the north and down for the south. Tested by test_jupiter_auroras.py::test_a_spot_lands_where_it_should."""
    away, angle = (90.0 - np.abs(lat)) * scale, np.radians(west)
    return pole[0] + away * np.sin(angle), pole[1] + np.where(np.asarray(lat) < 0, -1.0, 1.0) * away * np.cos(angle)


def on_map(view: np.ndarray, pole: tuple[float, float], scale: float, south: bool = False) -> np.ndarray:
    """Return a view from above a pole as a whole map, WIDTH wide, with nothing outside the view. Tested by test_jupiter_auroras.py::test_a_spot_lands_where_it_should."""
    half, out = WIDTH // 4, np.zeros((WIDTH // 2, WIDTH), np.float32)
    lat = (90.0 - (np.arange(half) + 0.5) * 360.0 / WIDTH)[:, None] * (-1 if south else 1)
    west = 180.0 - (np.arange(WIDTH) + 0.5)[None, :] * 360.0 / WIDTH
    x, y = (np.broadcast_to(a, (half, WIDTH)).astype(np.float32) for a in polar_pixels(lat, west, pole, scale))
    flat = cv2.remap(np.float32(view), x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    out[half:] = flat[::-1] if south else 0
    out[:half] = 0 if south else flat
    return out


def juno_strength(path) -> np.ndarray:
    """Return one of Juno's average maps as 0 to 1, from the brightest of its three ultraviolet colours, less its haze. Tested by test_jupiter_auroras.py::test_a_spot_lands_where_it_should."""
    img = next(fits_parts(path))[1].max(axis=0).astype(np.float32)
    return np.clip(img / max(img.max(), 1.0) - JUNO_FLOOR, 0.0, 1.0) / (1.0 - JUNO_FLOOR)


def juno_misplaced(path, pole: tuple[float, float]) -> float:
    """Return how many pixels polar_pixels is from one of Juno's maps at worst, by the latitude and west longitude the file gives each pixel. Tested by test_jupiter_auroras.py::test_only_the_auroras_change_the_clouds."""
    lat, west = (img.astype(np.float64) for _, img in list(fits_parts(path))[1:3])
    row, col = np.indices(lat.shape)
    x, y = polar_pixels(lat, west, pole, JUNO_SCALE)
    return float(np.hypot(x - col, y - row).max())


def webb_average(path, lat: np.ndarray, west: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return one of Webb's files as the average brightness of each place as if seen from overhead, how squarely Webb saw it, from 0 to 1, and whether it saw it in at least half the pictures. Tested by test_jupiter_auroras.py::test_a_spot_lands_where_it_should and test_the_ring_survives_and_edges_fade."""
    parts = [part for _, part in fits_parts(path)]
    img = next(p for p in parts if p.ndim == 2)[::WEBB_EVERY].astype(np.float32)
    when = next(p for p in parts if p.dtype.names and "cml" in p.dtype.names)[::WEBB_EVERY]
    north, facing = np.radians(when["dece"])[:, None], when["cml"][:, None]
    square = np.sin(lat) * np.sin(north) + np.cos(lat) * np.cos(north) * np.cos(np.radians(west - facing))
    saw = (img != 0) & np.isfinite(img) & (square > 0.05)
    times = np.maximum(saw.sum(axis=0), 1)
    return np.where(saw, img * square, 0).sum(axis=0) / times, np.where(saw, square, 0).sum(axis=0) / times, saw.mean(axis=0) >= 0.5


def from_above(grid: np.ndarray) -> np.ndarray:
    """Return a grid of Webb's, from 40 N up and all the way round, as a view from above the north pole. Tested by test_jupiter_auroras.py::test_a_spot_lands_where_it_should."""
    y, x = np.mgrid[:VIEW, :VIEW].astype(np.float32) - np.float32(VIEW_POLE[0])
    row = (90.0 - np.hypot(x, y) / VIEW_SCALE - WEBB_SOUTH) * WEBB_CELLS
    col = (360.0 - np.degrees(np.arctan2(x, y))) % 360.0 * WEBB_CELLS
    wide = np.float32(np.hstack([grid, grid[:, :1]]))       # the last cell runs on into the first
    return cv2.remap(wide, np.float32(col), np.float32(np.minimum(row, len(grid) - 1)), cv2.INTER_LINEAR, borderValue=0)


def blur(img: np.ndarray, seen: np.ndarray, deg: float) -> np.ndarray:
    """Return a view from above blurred by some degrees without letting unseen places darken it, and as it was where nothing is near. Tested by test_jupiter_auroras.py::test_the_ring_survives_and_edges_fade."""
    share = cv2.GaussianBlur(seen, (0, 0), deg * VIEW_SCALE)
    return cv2.GaussianBlur(img * seen, (0, 0), deg * VIEW_SCALE) / np.maximum(share, 1e-3)


def webb_strength(paths: list, grid) -> np.ndarray:
    """Join Webb's files into one view from above the pole, 0 to 1, each fading toward its edges and toward Jupiter's own edge, where Webb saw it aslant. Tested by test_jupiter_auroras.py::test_a_spot_lands_where_it_should and test_the_ring_survives_and_edges_fade."""
    with np.load(grid, allow_pickle=False) as z:
        shape, i, j = tuple(int(n) for n in z["shape"]), z["iinx"], z["jinx"]
    lat, west = np.radians(WEBB_SOUTH + j / WEBB_CELLS), 360.0 - i / WEBB_CELLS
    total, weight, best = (np.zeros((VIEW, VIEW), np.float32) for _ in range(3))
    for path in paths:
        flat = np.zeros((3, *shape), np.float32)
        flat[:, j, i] = webb_average(path, lat, west)
        seen = from_above(flat[2])
        img, square = (from_above(flat[k] * flat[2]) / np.maximum(seen, 0.01) for k in (0, 1))
        whole = cv2.morphologyEx((seen > 0.5).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        inside = cv2.distanceTransform(np.pad(whole, 1), cv2.DIST_L2, 5)[1:-1, 1:-1] / VIEW_SCALE
        seen = (seen > 0.5).astype(np.float32)
        aslant = smoothstep((0.35 - square) / 0.25)         # one of Webb's pixels covers many cells there
        img = blur(img, seen, 0.16) * (1 - aslant) + blur(img, seen, 0.9) * aslant
        keep = (smoothstep(inside / EDGE_DEG) * smoothstep((square - 0.1) / 0.3)).astype(np.float32)
        total, weight, best = total + img * keep, weight + keep, np.maximum(best, keep)
    low, high = WEBB_RANGE
    bright = np.maximum((total / np.maximum(weight, 1e-6) - low) / (high - low), 0.0)
    bright = np.where(bright > 0.7, 1.0 - 0.3 * np.exp((0.7 - bright) / 0.3), bright)   # a hard top would outline the brightest spot
    return bright ** 0.9 * smoothstep(bright / 0.08) * best


def centre(strength: np.ndarray) -> np.ndarray:
    """Return the middle of an aurora on a whole map, as a direction from Jupiter's centre: x toward longitude 0, y toward 90 E and z north. Tested by test_jupiter_auroras.py::test_only_the_auroras_change_the_clouds."""
    h, w = strength.shape
    lat, lon = np.radians(90.0 - (np.arange(h) + 0.5) * 180.0 / h), np.radians((np.arange(w) + 0.5) * 360.0 / w - 180.0)
    each = np.float64(strength) * np.cos(lat)[:, None]
    way = np.array([np.cos(lat) @ each @ np.cos(lon), np.cos(lat) @ each @ np.sin(lon), np.sin(lat) @ each.sum(axis=1)])
    return way / max(np.linalg.norm(way), 1e-9)


def paint(violet: np.ndarray, gold: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return how much of the clouds the auroras cover, 0 to 1, and their own light, from the strength of Juno's and of Webb's. Tested by test_jupiter_auroras.py::test_only_the_auroras_change_the_clouds."""
    v, g = violet[..., None], gold[..., None]
    light = v ** 1.6 * VIOLET * (1 - 0.9 * np.clip(1.6 * g, 0, 1))
    light = light + 1.15 * np.concatenate([g ** 0.9, 0.5 * g ** 1.25 + 0.3 * g ** 4, 0.08 * g + 0.55 * g ** 5], axis=-1)
    return 0.85 * np.maximum(violet, gold) ** 0.7, light


@register_layer("auroras")
class Auroras(Layer):
    """Juno's ultraviolet auroras at both poles in violet and Webb's infrared one at the north in gold, over whatever is under them. Tested by test_jupiter_auroras.py."""

    OPTIONS = {"juno": REQUIRED, "webb": REQUIRED, "webb_grid": REQUIRED}

    def inputs(self) -> dict:
        """Return each file's pinned hash, so a different file redraws the layer. Tested by test_jupiter_auroras.py::test_the_recipe_loads_with_every_file_pinned."""
        return {n: self.ctx.recipe.assets[n].sha256 for n in (*self.opts["juno"], *self.opts["webb"], self.opts["webb_grid"])}

    def prepare(self) -> None:
        """Read and place the three auroras at full size, then store their cover and light at the output's. Tested by test_jupiter_auroras.py::test_only_the_auroras_change_the_clouds."""
        w, h, file = self.ctx.width, self.ctx.height, self.ctx.input_path
        violet = sum(on_map(juno_strength(file(name)), pole, JUNO_SCALE, south)
                     for name, pole, south in zip(self.opts["juno"], JUNO_POLES, (False, True)))
        gold = on_map(webb_strength([file(n) for n in self.opts["webb"]], file(self.opts["webb_grid"])), VIEW_POLE, VIEW_SCALE)
        for name, img in zip(("violet", "gold"), (violet, gold)):
            self.store.put(name, resample_equirect(img, w, h).astype(np.float16))
        self.store.put_json("juno", {"misplaced": max(juno_misplaced(file(n), p) for n, p in zip(self.opts["juno"], JUNO_POLES))})

    def attach(self) -> None:
        """Memory-map both strengths. Tested by test_jupiter_auroras.py::test_only_the_auroras_change_the_clouds."""
        self.violet, self.gold = self.store.get("violet"), self.store.get("gold")

    def render(self, canvas: np.ndarray, t) -> None:
        """Lay the auroras over the clouds, in row strips. Tested by test_jupiter_auroras.py::test_only_the_auroras_change_the_clouds."""
        for y0 in range(0, canvas.shape[0], 128):
            rows = slice(y0, y0 + 128)
            cover, light = paint(self.violet[rows].astype(np.float32), self.gold[rows].astype(np.float32))
            canvas[rows] = canvas[rows] * (1 - cover[..., None]) + light

    def credits(self) -> list[str]:
        """Return both spacecraft's credits; the clouds' comes from the basemap layer. Tested by test_jupiter_auroras.py::test_the_credits_name_every_source."""
        return [JUNO_CREDIT, WEBB_CREDIT]


def checks(ctx, layers) -> list[Check]:
    """Verify Juno's maps are placed where their own latitudes and longitudes say, and that Webb's northern aurora has nearly the same middle as Juno's. Tested by test_jupiter_auroras.py::test_only_the_auroras_change_the_clouds."""
    layer = next(l for l in layers if l.TYPE == "auroras")
    worst, north = layer.store.get_json("juno")["misplaced"], np.arange(ctx.height)[:, None] < ctx.height // 2
    juno, webb = centre(layer.violet * north), centre(layer.gold * north)
    apart = float(np.degrees(np.arccos(np.clip(juno @ webb, -1.0, 1.0))))
    return [Check("Juno's maps lie where their own latitudes and longitudes say", worst < 0.5, f"at most {worst:.2f} pixels off"),
            Check("Webb's northern aurora lies on Juno's", apart < 10.0, f"their middles are {apart:.1f} degrees apart")]
