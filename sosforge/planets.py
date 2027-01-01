"""Whole maps of the other planets, Pluto and Ganymede, for the basemap layer to paint by name (design/v0/v0.9.46.md, design/v0/v0.9.53.md).

Mercury and Mars come as tiles from NASA's Solar System Treks. The others are files, downloaded once and checked against a fixed size and hash. Where a spacecraft or Hubble saw no part of a planet, that
part is filled with the plain colour beside it, never with invented detail.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from .fetch import Asset, cache_root, cached_call, ensure_asset, http_request
from .grid import linear_to_srgb, luminance, srgb_to_linear

LOG = logging.getLogger("sosforge.planets")
WIDTH = 4096                      # the size every map is kept at; the basemap layer resamples it to the output
MADE = 1                          # raise it when a map is made another way, so a cached one isn't reused
TREK = "https://trek.nasa.gov/tiles"
TREK_LEVEL = 3                    # 16 x 8 tiles of 256 pixels: 4096 x 2048
TREK_TILES = {
    "mercury": "Mercury/EQ/Mercury_MESSENGER_MDIS_Basemap_BDR_Mosaic_Global_166m",
    "mars": "Mars/EQ/Mars_Viking_MDIM21_ClrMosaic_global_232m",
}
CREDITS = {
    "mercury": "NASA/Johns Hopkins University Applied Physics Laboratory/Carnegie Institution of Washington and USGS "
               "Astrogeology, MESSENGER MDIS global basemap, via NASA's Solar System Treks",
    "venus": "NASA/JPL and USGS Astrogeology, Magellan radar C3-MDIR global mosaic",
    "mars": "NASA/JPL, NASA Ames and USGS Astrogeology, Viking colour mosaic MDIM 2.1, via NASA's Solar System Treks",
    "jupiter": "NASA/JPL/Space Science Institute, Cassini's map of Jupiter (PIA07782)",
    "pluto": "NASA/Johns Hopkins University Applied Physics Laboratory/Southwest Research Institute, New Horizons' map of Pluto (PIA11707)",
    "ganymede": "NASA/JPL and USGS Astrogeology, Voyager and Galileo global colour mosaic of Ganymede",
}
HUBBLE_CREDIT = ("NASA, ESA, A. Simon (NASA Goddard) and the Outer Planet Atmospheres Legacy (OPAL) program, Hubble Space "
                 "Telescope, via STScI's MAST, doi:10.17909/T9G593 (CC BY 4.0)")
CREDITS.update({p: HUBBLE_CREDIT for p in ("saturn", "uranus", "neptune")})
VENUS = Asset("venus", "https://planetarymaps.usgs.gov/mosaic/Venus_Magellan_C3-MDIR_Global_Mosaic_2025m.tif",
              "Venus_Magellan_C3-MDIR_Global_Mosaic_2025m.tif", 176335453,
              "833d5368564b626a787b6d0a2b2432a0afaa89f72d4b46e5221a19b3a01ec380")
JUPITER = Asset("jupiter", "https://assets.science.nasa.gov/content/dam/science/psd/photojournal/pia/pia07/pia07782/PIA07782.tif",
                "PIA07782.tif", 19456427, "f92ffc7a2fa0235c47ec8f1f168dd36bffeb6acc318292b237878a00a48cf7d9")
PLUTO = Asset("pluto", "https://assets.science.nasa.gov/content/dam/science/psd/photojournal/pia/pia11/pia11707/PIA11707.tif",
              "PIA11707.tif", 30681324, "cdee0025859fe36067da51f0e50137f3a39023d11c5b18d5c6f59fd8f53d2a60")
GANYMEDE = Asset("ganymede", "https://planetarymaps.usgs.gov/mosaic/Ganymede_Voyager_GalileoSSI_Global_ClrMosaic_1435m.tif",
                 "Ganymede_Voyager_GalileoSSI_Global_ClrMosaic_1435m.tif", 199204541,
                 "da47087e75bc530456d8206d5100ad3c687706353700b0cb44a8400957005a33")
# Both maps' own colours are strengthened or change from one photograph to the next. These are how bright a place is, and
# the colour of places that rank as bright in NASA's true colour picture of each (PIA19857 and PIA00716). Ganymede's are
# half as strong as its picture's, since the map is brighter and NASA calls the moon brownish gray.
PLUTO_TINT = ((0.010, 0.035, 0.112, 0.215, 0.278, 0.319, 0.359),
              ((2.01, 0.78, 0.23), (1.60, 0.88, 0.46), (1.49, 0.90, 0.54), (1.44, 0.91, 0.57), (1.41, 0.92, 0.59),
               (1.39, 0.92, 0.60), (1.35, 0.93, 0.64)))
GANYMEDE_TINT = ((0.072, 0.096, 0.130, 0.176, 0.231, 0.298, 0.400),
                 ((1.44, 0.91, 0.64), (1.33, 0.93, 0.70), (1.23, 0.96, 0.75), (1.16, 0.97, 0.81), (1.12, 0.98, 0.84),
                  (1.10, 0.98, 0.86), (1.08, 0.98, 0.91)))
GANYMEDE_GAIN = 1.3               # shows its dark and light ground across a room
# Radar has no colour: dark to bright echoes in the orange NASA gives Venus, after the light the Venera landers found.
VENUS_ECHO = (0.0, 0.25, 0.5, 0.75, 1.0)
VENUS_COLORS = ((0.05, 0.02, 0.01), (0.42, 0.17, 0.05), (0.78, 0.43, 0.14), (0.98, 0.76, 0.40), (1.0, 0.95, 0.80))
MERCURY_GAIN = 2.2                # Mercury is as dark as coal; this shows its craters across a room
MARS_GAINS = (1.5, 1.02, 0.52)    # the tiles lean purple; this brings the ground near NASA's own views of the globe


def _hubble(planet: str, rotation: str, band: str, size: int, sha256: str) -> Asset:
    """Name one of Hubble's yearly maps of a planet in one colour filter, all from observing cycle 32. Tested by test_planets.py::test_every_map_is_pinned_and_credited."""
    name = f"hlsp_opal_hst_wfc3-uvis_{planet}-{rotation}_{band}_v1_globalmap.fits"
    return Asset(f"{planet}_{band}", f"https://archive.stsci.edu/missions/hlsp/opal/cycle32/{planet}/{name}", name, size, sha256)


# Each planet's red, green and blue: the filter's file and the factor its readme gives to turn it into the share of
# sunlight sent back. Saturn's blue is a violet filter, as in OPAL's own colour maps. `seen` is the latitudes kept, north
# then south, and `hidden` a strip behind the rings.
HUBBLE = {
    "saturn": {"seen": (76.0, -82.0), "hidden": (5.4, -0.4), "bands": (
        (_hubble("saturn", "2025a", "f631n", 6482880, "6b893f4225a6982a45ff890815471e3b533a1d4e1333e9fac22fd8f809567cd4"), 0.00362),
        (_hubble("saturn", "2025a", "f502n", 6482880, "a24de5c3114451d40fd161d65c10ce1e0d13179478ee30367770b3b8d599cfbe"), 0.00285),
        (_hubble("saturn", "2025a", "f395n", 6482880, "d82e7b3642d5d236b1aa07db7e973178891f7ceef02270a2bc562a3f75751493"), 0.00231))},
    "uranus": {"seen": (90.0, 0.0), "hidden": None, "bands": (
        (_hubble("uranus", "2024a", "f657n", 1045440, "5d845517697edc5819b968d04d4c71a51f4ab3305597e6bcab904e1882fd989d"), 0.00442),
        (_hubble("uranus", "2024a", "f547m", 1045440, "70c8f37adccd7424d7b5047eb9ca06dd2c48e1d72a5697a0b1fb977339c1b5ff"), 0.00267),
        (_hubble("uranus", "2024a", "f467m", 1045440, "9f1df83fa672fbe31a084ca1a047be1c2dc87f30d918b2012ad6204a9947ac70"), 0.00318))},
    "neptune": {"seen": (32.0, -90.0), "hidden": None, "bands": (
        (_hubble("neptune", "2025b", "f657n", 1045440, "4c1dfb25262b3f59a258a4b63bdd8f361ab940384d21f2bed036b63c30ae49fd"), 0.00413),
        (_hubble("neptune", "2025b", "f547m", 1045440, "9b1460603fda80035225123012e692365bfd35d1c13a8466ce1c16ad7587c33e"), 0.00257),
        (_hubble("neptune", "2025b", "f467m", 1045440, "07bae2ebf6f6121911a9051c6fba024588c6dea990f14bdf702d38f4f2b035ba"), 0.00496))},
}
FADE_DEG = 10.0                   # how gently a map gives way to plain colour at the edge of what was seen
FITS_PIXELS = {"8": "u1", "16": ">i2", "32": ">i4", "-32": ">f4", "-64": ">f8"}
FITS_COLUMNS = {"L": "S1", "B": "u1", "I": ">i2", "J": ">i4", "K": ">i8", "E": ">f4", "D": ">f8"}


def fits_parts(path: Path) -> Iterator[tuple[dict, np.ndarray]]:
    """Yield each part of a FITS file as its header and its values as stored: an image with its rows first, or a table as records whose columns have names. Tested by test_planets.py::test_fits_parts."""
    raw, at = Path(path).read_bytes(), 0
    while at < len(raw) or not at:
        head = {}
        while "END" not in head:
            block = raw[at:at + 2880].decode("ascii", "replace")
            if len(block) < 2880:
                raise RuntimeError(f"{Path(path).name} is not a FITS file")
            for card in (block[i:i + 80] for i in range(0, 2880, 80)):
                head[card[:8].strip()] = card[10:].split("/")[0].strip().strip("'").strip()
            at += 2880
        shape = [int(head[f"NAXIS{i}"]) for i in range(int(head["NAXIS"]), 0, -1)]
        if head.get("XTENSION") == "BINTABLE":
            columns = []
            for name, form in ((head[f"TTYPE{i}"], head[f"TFORM{i}"]) for i in range(1, int(head["TFIELDS"]) + 1)):
                many, code = int(form[:-1] or 1), form[-1]
                columns.append((name, f"S{many}") if code == "A" else (name, FITS_COLUMNS[code], (many,) if many != 1 else ()))
            kind, shape = np.dtype(columns), shape[:1]
        else:
            kind = np.dtype(FITS_PIXELS[head["BITPIX"]])
        count = math.prod(shape) if shape else 0
        yield head, np.frombuffer(raw, kind, count, at).reshape(shape or (0,))
        at += -(-(count * kind.itemsize + int(head.get("PCOUNT", 0))) // 2880) * 2880


def read_fits(path: Path) -> np.ndarray:
    """Read the first image of a FITS file of 32-bit floats as (rows, columns), refusing any other kind. Tested by test_planets.py::test_read_fits."""
    head, img = next(fits_parts(path))
    if (head.get("BITPIX"), head.get("NAXIS")) != ("-32", "2"):
        raise RuntimeError(f"{Path(path).name} is not a flat FITS image of 32-bit floats")
    return img.astype(np.float32)


def fill_unseen(rgb: np.ndarray, seen: tuple[float, float], hidden: tuple[float, float] | None) -> np.ndarray:
    """Return a map with everything past the seen latitudes in the plain colour of their edge, faded in, and any strip hidden by rings bridged from one side to the other. Tested by test_planets.py::test_unseen_parts_become_plain_colour."""
    out, h = rgb.copy(), rgb.shape[0]
    lat = 90.0 - (np.arange(h) + 0.5) * 180.0 / h
    if hidden:
        above, below = np.flatnonzero(lat > hidden[0])[-1], np.flatnonzero(lat < hidden[1])[0]
        k = ((np.arange(above + 1, below) - above) / (below - above))[:, None, None]
        out[above + 1:below] = out[above] * (1 - k) + out[below] * k
    for limit, side in ((seen[0], 1.0), (seen[1], -1.0)):
        if abs(limit) >= 90:
            continue
        inside = (limit - lat) * side                       # degrees inside the seen edge
        plain = np.median(out[(inside >= 0) & (inside < 4)], axis=(0, 1))
        k = np.clip(inside / FADE_DEG, 0.0, 1.0)
        k = (k * k * (3 - 2 * k))[:, None, None].astype(np.float32)
        out = out * k + plain * (1 - k)
    return out


def even_out(rgb: np.ndarray, across_deg: float = 8.0) -> np.ndarray:
    """Return a map with the slow brightness changes round each latitude taken out, which come from joining separate pictures, keeping spots and bands. Tested by test_planets.py::test_joins_are_evened_out."""
    px, pad = across_deg * rgb.shape[1] / 360.0, rgb.shape[1] // 4
    wide = cv2.copyMakeBorder(rgb, 0, 0, pad, pad, cv2.BORDER_WRAP)
    slow = cv2.GaussianBlur(wide, (0, 0), sigmaX=px, sigmaY=max(px / 8, 0.5), borderType=cv2.BORDER_REPLICATE)[:, pad:-pad]
    return rgb * slow.mean(axis=1, keepdims=True) / np.maximum(slow, 1e-6)


def fill_gaps(img: np.ndarray, share: np.ndarray) -> np.ndarray:
    """Return a one-channel map with its gaps, where share is 0, filled by ever coarser averages of what surrounds them. Tested by test_planets.py::test_gaps_fill_from_what_surrounds_them."""
    if share.min() > 0.999 or min(img.shape) < 4:
        return np.where(share > 0, img, img[share > 0].mean() if (share > 0).any() else 0.0).astype(np.float32)
    half = (img.shape[1] // 2, img.shape[0] // 2)
    weight = cv2.resize(share, half, interpolation=cv2.INTER_AREA)
    small = cv2.resize(img * share, half, interpolation=cv2.INTER_AREA) / np.maximum(weight, 1e-6)
    coarse = fill_gaps(small.astype(np.float32), (weight > 0.02).astype(np.float32))
    return img * share + cv2.resize(coarse, img.shape[::-1], interpolation=cv2.INTER_LINEAR) * (1.0 - share)


def corners_to_cells(img: np.ndarray) -> np.ndarray:
    """Turn a map whose first and last columns are the same meridian, with a row on each pole, into one of whole cells, twice as wide as tall. Tested by test_planets.py::test_corners_become_cells."""
    img = img.astype(np.float32)
    return (img[:-1, :-1] + img[1:, :-1] + img[:-1, 1:] + img[1:, 1:]) / 4.0


def trek_map(name: str, refresh: bool = False) -> np.ndarray:
    """Fetch a planet's tiles from NASA's Solar System Treks, four at a time and each cached, and join them as linear-light RGB. Tested by test_planets.py::test_trek_tiles_join_in_place with stubbed tiles."""
    layer, rows = TREK_TILES[name], 2 ** TREK_LEVEL

    def tile(at: tuple[int, int]) -> np.ndarray:
        """Return one 256-pixel tile as RGB, refusing anything else. Tested by test_planets.py::test_trek_tiles_join_in_place."""
        url = f"{TREK}/{layer}/1.0.0/default/default028mm/{TREK_LEVEL}/{at[0]}/{at[1]}.jpg"
        path = cached_call("trek", {"url": url}, lambda: http_request(url, timeout=60), suffix=".jpg", max_age_days=3650, refresh=refresh)
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None or img.shape[:2] != (256, 256):
            path.unlink(missing_ok=True)
            raise RuntimeError(f"Treks returned an unusable tile for {name}: {url}")
        return img[..., ::-1]

    with ThreadPoolExecutor(4) as pool:
        tiles = list(pool.map(tile, [(r, c) for r in range(rows) for c in range(2 * rows)]))
    whole = np.vstack([np.hstack(tiles[r * 2 * rows:(r + 1) * 2 * rows]) for r in range(rows)])
    return srgb_to_linear(whole.astype(np.float32) / 255.0)


def mercury(refresh: bool = False) -> np.ndarray:
    """Return Mercury in its own grey, brightened. Its look is checked by eye; the tiles are tested by test_planets.py::test_trek_tiles_join_in_place."""
    return trek_map("mercury", refresh) * MERCURY_GAIN


def mars(refresh: bool = False) -> np.ndarray:
    """Return Mars with its ground warmed and its ice left white. Tested by test_planets.py::test_mars_keeps_its_ice_white."""
    return warm(trek_map("mars", refresh))


def warm(rgb: np.ndarray) -> np.ndarray:
    """Apply Mars's colour balance to everything but the brightest places, its ice and frost. Tested by test_planets.py::test_mars_keeps_its_ice_white."""
    ice = np.clip((luminance(rgb) - 0.30) / 0.30, 0.0, 1.0)[..., None]
    return rgb * (np.float32(MARS_GAINS) * (1 - ice) + ice)


def venus(refresh: bool = False) -> np.ndarray:
    """Return the radar map of Venus in orange with its gaps filled. Its look is checked by eye; the filling is tested by test_planets.py::test_gaps_fill_from_what_surrounds_them."""
    import tifffile
    echo = tifffile.imread(str(ensure_asset(VENUS, force=refresh)))
    size = (WIDTH, WIDTH // 2)
    share = cv2.resize(cv2.erode((echo > 0).astype(np.uint8) * 255, np.ones((9, 9), np.uint8)), size, interpolation=cv2.INTER_AREA) / np.float32(255)
    mean = cv2.resize(np.where(echo > 0, echo, np.uint8(0)), size, interpolation=cv2.INTER_AREA) / np.float32(255)
    share = (share > 0.999).astype(np.float32)
    filled = fill_gaps(mean.astype(np.float32), share)
    return srgb_to_linear(np.stack([np.interp(filled, VENUS_ECHO, c) for c in zip(*VENUS_COLORS)], axis=-1).astype(np.float32))


def jupiter(refresh: bool = False) -> np.ndarray:
    """Return Cassini's map of Jupiter as NASA published it. Its look is checked by eye; its shape is tested by fetch_planet's check."""
    import tifffile
    return corners_to_cells(srgb_to_linear(tifffile.imread(str(ensure_asset(JUPITER, force=refresh))).astype(np.float32) / 255.0))


def hubble(name: str, refresh: bool = False) -> np.ndarray:
    """Mix Hubble's red, green and blue filters by the sunlight each sends back, so the colour is near what the eye would see, fill what it couldn't see and even out the joins. Its look is checked by eye; the filling is tested by test_planets.py::test_unseen_parts_become_plain_colour."""
    planet = HUBBLE[name]
    rgb = np.stack([read_fits(ensure_asset(a, force=refresh)) * k for a, k in planet["bands"]], axis=-1).astype(np.float32)
    rgb = corners_to_cells(rgb) if rgb.shape[1] % 2 else rgb
    rgb = even_out(fill_unseen(rgb, planet["seen"], planet["hidden"]))
    return rgb * np.float32(0.88 / np.percentile(rgb, 99.5))


def seen_part(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return an 8-bit colour map as linear light at WIDTH, and which of its places were wholly seen, black being unseen in the source. Tested by test_planets.py::test_the_unseen_south_settles_to_one_colour."""
    size, light = (WIDTH, WIDTH // 2), srgb_to_linear(np.arange(256, dtype=np.float32) / 255.0).astype(np.float32)
    seen = cv2.erode((img.max(axis=-1) > 0).astype(np.uint8), np.ones((9, 9), np.uint8)).astype(np.float32)
    rgb = np.stack([cv2.resize(light[img[..., i]], size, interpolation=cv2.INTER_AREA) for i in range(3)], axis=-1)
    return rgb, (cv2.resize(seen, size, interpolation=cv2.INTER_AREA) > 0.999).astype(np.float32)


def fill_round(rgb: np.ndarray, share: np.ndarray) -> np.ndarray:
    """Return a colour map with its gaps filled from around them, joining up where the map's two sides meet. Tested by test_planets.py::test_gaps_fill_across_the_maps_edge."""
    pad = rgb.shape[1] // 4
    wide, known = (cv2.copyMakeBorder(a, 0, 0, pad, pad, cv2.BORDER_WRAP) for a in (rgb * share[..., None], share))
    return np.stack([fill_gaps(wide[..., i], known)[:, pad:-pad] for i in range(3)], axis=-1)


def settle(rgb: np.ndarray, share: np.ndarray, fade_deg: float = 25.0) -> np.ndarray:
    """Return a filled map whose unseen parts fade, with distance from what was seen, into the one plain colour of its edge. Tested by test_planets.py::test_the_unseen_south_settles_to_one_colour."""
    away = cv2.distanceTransform((share == 0).astype(np.uint8), cv2.DIST_L2, 5) * 180.0 / rgb.shape[0]
    if not away.any():
        return rgb
    plain = np.median(rgb[(away > 0) & (away < 4)], axis=0)
    k = np.clip(away / fade_deg, 0.0, 1.0)
    k = (k * k * (3 - 2 * k))[..., None].astype(np.float32)
    return rgb * (1 - k) + plain * k


def tint(rgb: np.ndarray, table: tuple) -> np.ndarray:
    """Return a map recoloured by how bright each place is, from a table of brightnesses and their colours, keeping its brightness. Tested by test_planets.py::test_tint_keeps_the_brightness."""
    bright = luminance(rgb)
    colour = np.stack([np.interp(bright, table[0], c) for c in zip(*table[1])], axis=-1).astype(np.float32)
    return colour * (bright / luminance(colour))[..., None]


def pluto(refresh: bool = False) -> np.ndarray:
    """Return New Horizons' map of Pluto in true colour, the south it couldn't see in plain colour. Its look is checked by eye; the filling is tested by test_planets.py::test_the_unseen_south_settles_to_one_colour."""
    import tifffile
    rgb, share = seen_part(tifffile.imread(str(ensure_asset(PLUTO, force=refresh))))
    return settle(tint(fill_round(rgb, share), PLUTO_TINT), share)


def ganymede(refresh: bool = False) -> np.ndarray:
    """Return Voyager's and Galileo's map of Ganymede in one even colour, brightened, with its small gaps filled. Its look is checked by eye; the filling is tested by test_planets.py::test_gaps_fill_across_the_maps_edge."""
    import tifffile
    img = np.moveaxis(tifffile.imread(str(ensure_asset(GANYMEDE, force=refresh))), 0, -1)
    img[:, 0] = 0                                           # the file's first column is damaged, so it counts as unseen
    rgb, share = seen_part(img)
    return tint(fill_round(rgb, share), GANYMEDE_TINT) * GANYMEDE_GAIN


MAKERS = {"mercury": mercury, "venus": venus, "mars": mars, "jupiter": jupiter, "pluto": pluto, "ganymede": ganymede,
          **{p: (lambda refresh=False, p=p: hubble(p, refresh)) for p in HUBBLE}}


def fetch_planet(name: str, refresh: bool = False) -> Path:
    """Return a planet's whole map as a 2:1 TIFF in the shared cache, 16 bits a channel so smooth planets show no bands, making it the first time. Tested by test_planets.py::test_a_planet_is_made_once with a stubbed maker."""
    import tifffile
    path = cache_root() / "planets" / f"{name}_v{MADE}.tif"
    if path.exists() and not refresh:
        return path
    rgb = linear_to_srgb(np.clip(MAKERS[name](refresh), 0.0, 1.0))
    if rgb.shape[1] != 2 * rgb.shape[0]:
        raise RuntimeError(f"the map of {name} is {rgb.shape[1]}x{rgb.shape[0]}, not twice as wide as tall")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.part.tif")
    tifffile.imwrite(str(tmp), np.round(rgb * 65535).astype(np.uint16), photometric="rgb")
    tmp.replace(path)
    LOG.info("map of %s made, %dx%d", name, rgb.shape[1], rgb.shape[0])
    return path
