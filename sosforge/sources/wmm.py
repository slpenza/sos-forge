"""The World Magnetic Model 2025: Earth's magnetic field at any place from 2025 to 2030, computed here from the model's
published coefficients (design/v0/v0.9.45.md). It is made by NOAA's National Centers for Environmental Information and
the British Geological Survey; NOAA says it is in the public domain and may be used freely, and asks to be cited."""
from __future__ import annotations

import logging
import math
import zipfile

import numpy as np

from ..fetch import Asset, ensure_asset, sha256_file
from ..recipe import RecipeError, check_keys
from ..registry import register_source
from .base import GridField

LOG = logging.getLogger("sosforge.wmm")
COEFFICIENTS = Asset("wmm2025", "https://www.ncei.noaa.gov/sites/default/files/2024-12/WMM2025COF.zip", "WMM2025COF.zip",
                     42887, "2e76569370d081f2cd7919490218bd094ca9afde347b198eff5621e0af460d03")
MEMBER = "WMM2025COF/WMM2025.COF"
# How NOAA asks for the model's values to be cited (checked 27 Dec 2026).
ATTRIBUTION = ("NOAA NCEI Geomagnetic Modeling Team and British Geological Survey (2024), World Magnetic Model 2025, "
               "doi:10.25921/aqfd-sd83")
YEARS = (2025.0, 2030.0)            # the years the model is made for
REFERENCE_RADIUS_KM = 6371.2        # the sphere the coefficients are given on
WGS84_A_KM, WGS84_F = 6378.137, 1 / 298.257223563


def parse_cof(text: str) -> tuple[float, np.ndarray]:
    """Read a WMM coefficient file into its first year and rows of n, m, g, h and their yearly changes, in nanotesla. Tested by test_wmm.py::test_field_matches_the_published_values and test_wmm_source_grid."""
    lines = text.splitlines()
    try:
        rows = [[float(x) for x in line.split()] for line in lines[1:] if line.strip() and not line.startswith("9999")]
        if not rows or any(len(r) != 6 for r in rows):
            raise ValueError("expected rows of six numbers")
        return float(lines[0].split()[0]), np.array(rows)
    except (ValueError, IndexError) as exc:
        raise RecipeError(f"not a World Magnetic Model coefficient file ({exc})") from None


def legendre(degree: int, theta: np.ndarray) -> tuple[dict, dict]:
    """Return the Schmidt semi-normalised Legendre functions of cos(theta) and their slopes in theta, keyed by (n, m). Tested by test_wmm.py::test_field_matches_the_published_values."""
    c, s = np.cos(theta), np.sin(theta)
    p, dp = {(0, 0): np.ones_like(c)}, {(0, 0): np.zeros_like(c)}
    for n in range(1, degree + 1):
        for m in range(n + 1):
            if n == m:
                k = 1.0 if n == 1 else math.sqrt((2 * n - 1) / (2 * n))
                p[n, m] = k * s * p[n - 1, m - 1]
                dp[n, m] = k * (c * p[n - 1, m - 1] + s * dp[n - 1, m - 1])
                continue
            k = math.sqrt(n * n - m * m)
            j = math.sqrt((n - 1) ** 2 - m * m) if n - 2 >= m else 0.0
            q, dq = (p[n - 2, m], dp[n - 2, m]) if j else (0.0, 0.0)
            p[n, m] = ((2 * n - 1) * c * p[n - 1, m] - j * q) / k
            dp[n, m] = ((2 * n - 1) * (c * dp[n - 1, m] - s * p[n - 1, m]) - j * dq) / k
    return p, dp


def field_xyz(cof: tuple[float, np.ndarray], year: float, lat_deg, lon_deg, height_km=0.0) -> tuple:
    """Return the field's north, east and down parts in nanotesla at geodetic latitudes, longitudes and heights above the WGS84 ellipsoid, which broadcast together. Tested by test_wmm.py::test_field_matches_the_published_values against the model's own 100 test values."""
    epoch, rows = cof
    lat = np.radians(np.clip(np.asarray(lat_deg, float), -89.9999, 89.9999))   # east is undefined at the poles themselves
    lon, h = np.radians(np.asarray(lon_deg, float)), np.asarray(height_km, float)
    e2 = WGS84_F * (2 - WGS84_F)
    normal = WGS84_A_KM / np.sqrt(1 - e2 * np.sin(lat) ** 2)
    rho, z = (normal + h) * np.cos(lat), (normal * (1 - e2) + h) * np.sin(lat)
    r = np.hypot(rho, z)
    centric = np.arcsin(z / r)
    theta = np.pi / 2 - centric
    p, dp = legendre(int(rows[:, 0].max()), theta)
    north = east = down = 0.0
    for n, m, g, h_, dg, dh in rows:
        n, m = int(n), int(m)
        g, h_ = g + dg * (year - epoch), h_ + dh * (year - epoch)
        k = (REFERENCE_RADIUS_KM / r) ** (n + 2)
        cos, sin = np.cos(m * lon), np.sin(m * lon)
        north = north + k * (g * cos + h_ * sin) * dp[n, m]
        east = east + k * m * (g * sin - h_ * cos) * p[n, m] / np.sin(theta)
        down = down - k * (n + 1) * (g * cos + h_ * sin) * p[n, m]
    tilt = centric - lat                                             # from Earth's centre to the ellipsoid's vertical
    return north * np.cos(tilt) - down * np.sin(tilt), east, north * np.sin(tilt) + down * np.cos(tilt)


def dip_pole(cof: tuple[float, np.ndarray], year: float, north: bool) -> tuple[float, float]:
    """Find a magnetic pole, where the field points straight down (north) or up (south), as latitude and longitude, by closing in on the least sideways field. Tested by test_wmm.py::test_wmm_source_grid against the positions NOAA publishes."""
    lat0, lon0, dlat, dlon = (80.0 if north else -70.0), 0.0, 10.0, 180.0
    for _ in range(12):
        lats = np.clip(np.linspace(lat0 - dlat, lat0 + dlat, 41), -89.99, 89.99)
        lons = np.linspace(lon0 - dlon, lon0 + dlon, 81)
        x, y, _z = field_xyz(cof, year, lats[:, None], lons[None, :])
        i, j = np.unravel_index(np.argmin(np.hypot(x, y)), (41, 81))
        lat0, lon0, dlat, dlon = float(lats[i]), float(lons[j]), dlat / 4, dlon / 4
    return lat0, (lon0 + 180.0) % 360.0 - 180.0


@register_source("wmm")
def wmm(opts: dict, ctx) -> GridField:
    """Compute how strong Earth's magnetic field is at the surface, in microtesla, on a grid of cells_per_degree for one decimal year, with its weakest and strongest values and places and both magnetic poles as numbers for HUD templates. Tested by test_wmm.py::test_wmm_source_grid with a stubbed download."""
    check_keys("source wmm", opts, {"year", "cells_per_degree"})
    year, cells = float(opts.get("year", YEARS[0])), int(opts.get("cells_per_degree", 2))
    if not YEARS[0] <= year <= YEARS[1]:
        raise RecipeError(f"source wmm: year must be from {YEARS[0]:.0f} to {YEARS[1]:.0f}, the years the model is made for")
    if not 1 <= cells <= 12:
        raise RecipeError("source wmm: cells_per_degree must be from 1 to 12")
    path = ensure_asset(COEFFICIENTS, force=bool(getattr(ctx, "refresh", False)))
    with zipfile.ZipFile(path) as zf:
        cof = parse_cof(zf.read(MEMBER).decode("ascii"))
    lats, lons = np.linspace(-90, 90, 180 * cells + 1), np.arange(360 * cells) / cells - 180.0
    x, y, z = field_xyz(cof, year, lats[:, None], lons[None, :])
    total = np.sqrt(x * x + y * y + z * z) / 1000.0
    stats = {"field_year": year}
    for name, at in (("weakest", total.argmin()), ("strongest", total.argmax())):
        i, j = np.unravel_index(at, total.shape)
        stats |= {name: float(total[i, j]), f"{name}_lat": float(lats[i]), f"{name}_lon": float(lons[j])}
    for name in ("north", "south"):
        stats[f"{name}_pole_lat"], stats[f"{name}_pole_lon"] = dip_pole(cof, year, name == "north")
    LOG.info("wmm: %.1f to %.1f microtesla in %.1f, weakest at %.1f, %.1f", stats["weakest"], stats["strongest"], year,
             stats["weakest_lat"], stats["weakest_lon"])
    return GridField(total.astype(np.float32), -180.0, 1 / cells, -90.0, 1 / cells, attribution=ATTRIBUTION,
                     license="Public domain", fingerprint=f"{sha256_file(path)[:16]}-{year}-{cells}", stats=stats)
