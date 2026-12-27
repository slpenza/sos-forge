"""Marks for Magnetic Field Strength: thin coastlines, both magnetic poles, and the weak patch's edge and label, all
found in the field the grid layer draws, so they move with its year."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageDraw

from sosforge import Check, Layer, register_layer
from sosforge.grid import EARTH_RADIUS_M, angular_radius_px, parse_color, resample_equirect
from sosforge.hud import PANEL_EDGE, SUB_RGB, TITLE_RGB, load_font
from sosforge.layers.gridlayer import contour_lines, sample_field
from sosforge.layers.regions import rasterise
from sosforge.panels import Placement, composite, panel_pixels, premultiply
from sosforge.sources import load_source

SUPERSAMPLE = 3
RING_DEG = 5.0                      # the size of the ring drawn round each marked place
LABEL_FILL = (10, 12, 18, 225)      # darker than a HUD panel, since the weak patch's edge runs behind its label


def coast_mask(land: np.ndarray, width: int, height: int) -> np.ndarray:
    """Return 0..1 coverage of a thin line along the edge of a land mask drawn at a finer size. Tested by test_wmm.py::test_marks_sit_on_the_field."""
    share = cv2.GaussianBlur(resample_equirect(land.astype(np.float32), width, height), (0, 0), max(0.7, width / 4096))
    return np.clip(4.0 * share * (1.0 - share), 0.0, 1.0)


def label_panel(pw: int, ph: int, title: str, sub: str) -> np.ndarray:
    """Draw a label as premultiplied RGBA of pw x ph pixels: a title over an optional second line, in the HUD's colours. Tested by test_wmm.py::test_marks_sit_on_the_field for where it lands; its look is checked by eye."""
    w, h = pw * SUPERSAMPLE, ph * SUPERSAMPLE
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=0.24 * h, fill=LABEL_FILL, outline=PANEL_EDGE, width=max(1, int(0.02 * h)))
    rows = [("bold", title, TITLE_RGB, 0.40 if sub else 0.56, 0.40)] + ([("regular", sub, SUB_RGB, 0.24, 0.76)] if sub else [])
    for weight, text, rgb, size, base in rows:
        font = load_font(weight, size * h)
        font = load_font(weight, size * h * min(1.0, 0.88 * w / font.getlength(text)))
        d.text((w / 2, (base if sub else 0.5) * h), text, font=font, fill=rgb, anchor="mm")
    return premultiply(np.asarray(img), (pw, ph))


def ring_panel(size: int) -> np.ndarray:
    """Draw a white ring with a dot at its centre as premultiplied RGBA of size x size pixels. Tested by test_wmm.py::test_marks_sit_on_the_field."""
    s = size * SUPERSAMPLE
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for r, wide, fill in ((0.40, 0.17, (10, 12, 18, 150)), (0.37, 0.09, (255, 255, 255, 255))):
        d.ellipse([s * (0.5 - r), s * (0.5 - r), s * (0.5 + r), s * (0.5 + r)], outline=fill, width=max(1, int(wide * s)))
    d.ellipse([s * 0.42, s * 0.42, s * 0.58, s * 0.58], fill=(255, 255, 255, 255))
    return premultiply(np.asarray(img), (size, size))


@register_layer("field_marks")
class FieldMarks(Layer):
    """Coastlines, rings on both magnetic poles and on the weakest place, and their labels. Tested by test_wmm.py::test_marks_sit_on_the_field."""

    OPTIONS = {"coastlines": {"type": "natural_earth"}, "color": "#ffffff", "coast_opacity": 0.6,
               "weak_below": 25.0, "weak_km": 60.0}

    def _field(self):
        """Load the field the recipe's grid layer draws, once per process. Tested by test_wmm.py::test_marks_sit_on_the_field."""
        if getattr(self, "_loaded", None) is None:
            spec = next(s for s in self.ctx.recipe.layers if s["type"] == "grid")
            self._loaded = load_source(spec["source"], self.ctx)
        return self._loaded

    def inputs(self) -> dict:
        """Fingerprint the field and the coastlines, so either changing redraws the marks. Tested indirectly by test_wmm.py::test_marks_sit_on_the_field."""
        self._coast = load_source(self.opts["coastlines"], self.ctx)
        return {"field": self._field().fingerprint, "coast": self._coast.fingerprint}

    def prepare(self) -> None:
        """Draw the coastlines, from twice the output size, and the line round the weak patch as one coverage map, and store the places to mark. Tested by test_wmm.py::test_marks_sit_on_the_field."""
        w, h = self.ctx.width, self.ctx.height
        ids, _border = rasterise(self._coast, 2 * w, 2 * h)
        coast = coast_mask(ids > 0, w, h) * self.opts["coast_opacity"]
        weak = sample_field(self._field(), w, h) - float(self.opts["weak_below"])
        edge = contour_lines(weak, 1e6, max(1.6, angular_radius_px(self.opts["weak_km"] * 1000.0, w, EARTH_RADIUS_M)))
        self.store.put("lines", np.maximum(coast, edge).astype(np.float16))
        self.store.put_json("meta", {"stats": self._field().stats, "license": self._coast.license})

    def places(self) -> dict[str, tuple[float, float]]:
        """Return the latitude and longitude of the weakest place and of each magnetic pole. Tested by test_wmm.py::test_marks_sit_on_the_field."""
        s = self.meta["stats"]
        return {k: (s[f"{k}_lat"], s[f"{k}_lon"]) for k in ("weakest", "north_pole", "south_pole")}

    def attach(self) -> None:
        """Memory-map the lines and place each ring and label on the globe. Tested by test_wmm.py::test_marks_sit_on_the_field."""
        self.lines, self.meta = self.store.get("lines"), self.store.get_json("meta")
        self.rgb = parse_color(self.opts["color"])
        places, w, h = self.places(), self.ctx.width, self.ctx.height
        self.stamps = []
        for lat, lon in places.values():
            size = panel_pixels(w, lat, RING_DEG, RING_DEG)[0]
            self.stamps.append((ring_panel(size), Placement.build(w, h, lon, lat, RING_DEG, RING_DEG, size, size)))
        labels = [("Weak patch", "Satellites overhead get more radiation", -14.0, -48.5, 34.0, 8.5),
                  (f"Weakest: {self.meta['stats']['weakest']:.0f} µT", "", places["weakest"][1], places["weakest"][0] - 6.0, 19.0, 4.5),
                  ("North magnetic pole", "", places["north_pole"][1], places["north_pole"][0] - 7.5, 24.0, 4.5),
                  ("South magnetic pole", "", places["south_pole"][1], places["south_pole"][0] - 6.5, 24.0, 4.5)]
        for title, sub, lon, lat, wide, tall in labels:
            pw, ph = panel_pixels(w, lat, wide, tall)
            self.stamps.append((label_panel(pw, ph, title, sub), Placement.build(w, h, lon, lat, wide, tall, pw, ph)))

    def render(self, canvas: np.ndarray, t) -> None:
        """Draw the coastlines and the weak patch's edge over the field, in row strips. Tested by test_wmm.py::test_marks_sit_on_the_field."""
        for y0 in range(0, canvas.shape[0], 128):
            a = self.lines[y0:y0 + 128].astype(np.float32)[..., None]
            canvas[y0:y0 + 128] = canvas[y0:y0 + 128] * (1 - a) + self.rgb * a

    def overlay(self, frame: np.ndarray, t) -> None:
        """Lay the rings and labels onto the finished picture. Tested by test_wmm.py::test_marks_sit_on_the_field."""
        for rgba, placement in self.stamps:
            composite(frame, rgba, placement)

    def credits(self) -> list[str]:
        """Return the coastlines' attribution; the field's comes from the grid layer. Tested by test_wmm.py::test_marks_sit_on_the_field."""
        return [load_source(self.opts["coastlines"], self.ctx).attribution]


def checks(ctx, layers) -> list[Check]:
    """Verify the drawn field's weakest and strongest places are where the model puts them: South America or the South Atlantic, and between Australia and Antarctica. Tested by test_wmm.py::test_marks_sit_on_the_field."""
    grid = next(l for l in layers if l.TYPE == "grid")
    s = grid.values(None)
    return [Check("weakest field over South America or the South Atlantic",
                  -40 < s["weakest_lat"] < -10 and -80 < s["weakest_lon"] < 10,
                  f"{s['weakest']:.1f} µT at {s['weakest_lat']:.1f}, {s['weakest_lon']:.1f}"),
            Check("strongest field between Australia and Antarctica",
                  -75 < s["strongest_lat"] < -45 and 100 < s["strongest_lon"] < 170,
                  f"{s['strongest']:.1f} µT at {s['strongest_lat']:.1f}, {s['strongest_lon']:.1f}")]
