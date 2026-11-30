"""Headless Google Chrome tests of a built site, served with the CSP CloudFront sends (design/v0/v0.4.1.md).

They need Playwright and Google Chrome (pip install -e ".[browser]"; CI also runs playwright install chrome). Without
them the module is skipped, unless SOSFORGE_BROWSER_TESTS=1, as in CI, makes a missing browser a failure.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest

from sosforge import site
from test_site import make_dataset

REQUIRED = os.environ.get("SOSFORGE_BROWSER_TESTS") == "1"
# The live site's Ask & Answer API, which ask.lock.json's release is fetched from; its settings are in sos-site.
ASK_BASE = "https://ask.stevenpenza.com"
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    if REQUIRED:
        raise
    pytest.skip("Playwright is not installed (pip install -e '.[browser]')", allow_module_level=True)

sys.path.insert(0, str(site.REPO_ROOT / "tools"))
from smoke import download_urls, preview_paths, uncounted, watch  # noqa: E402

CONFIG = '''[site]
domain = "test.example"
[[datasets]]
slug = "tiny"
release = "data-1"
preview = "tiny_256x128_h264.zip"
downloads = ["tiny_256x128.zip", "tiny_256x128_h264.zip"]
lengths = [3]
label_style = true
dates = "1 Jan - 2 Jan 2026"
per = { unit = "day", count = 2 }
sources = [{ label = "Test source", url = "https://example.com/source" }]
[[datasets]]
slug = "second"
release = "data-1"
preview = "second_256x128_h264.zip"
downloads = ["second_256x128.zip"]
noaa_catalog = "https://sos.noaa.gov/catalog/datasets/second/"
[[datasets]]
slug = "still"
release = "data-1"
preview = "still_256x128.zip"
downloads = ["still_256x128.zip"]
'''


CHANGES = [
    {"version": "v0.2.0", "date": "2026-11-24", "notes": "https://example.org/v0.2.0",
     "entries": [{"kind": "New dataset", "text": "Tiny joins the gallery."}, {"kind": "Simulator", "text": "Labels on the sphere."}]},
    {"version": "v0.1.0", "date": "2026-11-02", "notes": "https://example.org/v0.1.0",
     "entries": [{"kind": "Gallery", "text": "Cards play their previews."}, {"kind": "Help", "text": "Ask from home."}]},
]


HELP_FRAME = """
[help]
bar = "./site/help-bar.html"
title = { site = "SOS Forge", section = "Help" }
layout = "desk"
ask = { heading = "Ask about sos-forge", suggestions = 3, showHeading = false }
"""


def deployed_csp(ask_origin: str = "", help_pages: bool = False) -> str:
    """Return the Content-Security-Policy CloudFront sends on site pages, or on /help/ (inline scripts allowed), from site/csp.mjs (which sos-site's stack imports) through node. Helper; not itself tested."""
    args = json.dumps({"askOrigin": ask_origin, "inlineScripts": help_pages})
    js = f"import({json.dumps((site.REPO_ROOT / 'site' / 'csp.mjs').as_uri())}).then(m => process.stdout.write(m.csp({args})))"
    return subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout


def build_fixture(tmp, config, **build):
    """Build the fixture site (two tiny movies, one with an extra length, the labels style, a version for each with its own labels, and a source, and a still) from a config. Helper; not itself tested."""
    dist = tmp / "dist"
    make_dataset(dist / "tiny_h264", name="Tiny (H.264)")
    for folder, word in (("tiny_3s", "Three"), ("tiny_labels", "Label"), ("tiny_3s_labels", "Both")):
        make_dataset(dist / folder, codec="mpeg4", name=folder)
        (dist / folder / "labels.txt").write_text("".join(f"{word} {i}\n" for i in range(30)))
    with (dist / "tiny_h264" / "playlist.sos").open("a") as f:
        f.write("lastdwell = 3000\n")   # hold the last frame, as SOS does, so the label's end state lasts long enough to see
    make_dataset(dist / "second_h264", name="Second (H.264)")
    (dist / "still").mkdir()
    cv2.imwrite(str(dist / "still" / "still_256x128.jpg"), np.full((128, 256, 3), 90, np.uint8))
    (dist / "still" / "playlist.sos").write_text("name = Still\ndescription = {{ A still. }}\ndata = still_256x128.jpg\n")
    (tmp / "site.toml").write_text(config)
    site.build_site(tmp / "site.toml", tmp / "site", dist=dist, **build)
    # What's new comes from the repo's real tags, which CI's shallow checkout lacks: the fixture's list is fixed.
    (tmp / "site" / "changes.json").write_text(json.dumps({"versions": CHANGES}))
    return tmp / "site"


def serve(root, ask_origin=""):
    """Serve a built site as CloudFront does, with the site CSP everywhere and the help one under /help/ and byte ranges so videos can seek, returning (origin, server). Helper; not itself tested."""
    policies = {False: deployed_csp(ask_origin), True: deployed_csp(ask_origin, help_pages=True)}

    class Handler(http.server.SimpleHTTPRequestHandler):
        """Serve the built site with CloudFront's CSPs and no request logging. Fixture helper; not itself tested."""

        def end_headers(self):
            """Add the CSP CloudFront sends for this path, and say byte ranges are served. Fixture helper; not itself tested."""
            self.send_header("Content-Security-Policy", policies[self.path.startswith("/help/")])
            self.send_header("Accept-Ranges", "bytes")
            super().end_headers()

        def do_GET(self):
            """Serve the asked byte range as a 206, as CloudFront does (without it Chrome can't seek a video and jumps back to the start), or else the whole file. Fixture helper; not itself tested."""
            rng = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            path = Path(self.translate_path(self.path))
            if not rng or not path.is_file():
                return super().do_GET()
            data = path.read_bytes()
            start, end = int(rng[1]), min(int(rng[2]) if rng[2] else len(data) - 1, len(data) - 1)
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(str(path)))
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            self.wfile.write(data[start:end + 1])

        def log_message(self, *args):
            """Keep test output quiet. Fixture helper; not itself tested."""

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}", server


@pytest.fixture(scope="module")
def origin(tmp_path_factory):
    """Serve the fixture site built without Ask & Answer, and yield its origin. Fixture; not itself tested."""
    url, server = serve(build_fixture(tmp_path_factory.mktemp("browser"), CONFIG))
    yield url
    server.shutdown()


@pytest.fixture(scope="module")
def origin_ask(tmp_path_factory):
    """Serve the fixture site built with the real pinned Ask & Answer release, fetched from its API ($SOSFORGE_ASK_BASE, else the live site's) and checked against ask.lock.json, and yield (origin, API base); skipped when the API can't be reached, unless SOSFORGE_BROWSER_TESTS=1. Fixture; not itself tested."""
    base = (os.environ.get("SOSFORGE_ASK_BASE") or ASK_BASE).rstrip("/")
    try:
        root = build_fixture(tmp_path_factory.mktemp("browser_ask"), CONFIG + HELP_FRAME, ask_base=base)
    except Exception as exc:
        if REQUIRED:
            raise
        pytest.skip(f"the pinned Ask & Answer release could not be fetched from {base}: {exc}")
    url, server = serve(root, base)
    yield url, base
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    """Launch Google Chrome headless through Playwright, skipping (or failing in CI) when it isn't available. Fixture; not itself tested."""
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome", headless=True)
        except Exception as exc:
            if REQUIRED:
                raise
            pytest.skip(f"Google Chrome is not available to Playwright: {exc}")
        yield b
        b.close()


def open_page(browser, origin, path):
    """Open a page at desktop size, watching it for problems from the first request. Helper; not itself tested."""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    problems = watch(page, origin)
    page.goto(origin + path, wait_until="networkidle")
    return page, problems


def test_watch_catches_errors(browser, origin):
    """Checks the problem watcher records a script error, a CSP violation and a missing same-origin file, so a clean page means clean. Covers tools/smoke.py watch; this test is not itself tested."""
    page, problems = open_page(browser, origin, "/404.html")
    page.evaluate("""() => { setTimeout(() => { throw new Error('boom'); });
        const s = document.createElement('script'); s.src = 'https://example.com/x.js'; document.body.append(s);
        fetch('/missing.json').catch(() => {}); }""")
    page.wait_for_timeout(800)
    text = "\n".join(problems)
    assert "boom" in text and "Content Security Policy" in text and "HTTP 404" in text and "missing.json" in text


@pytest.mark.parametrize("path", ["/", "/simulator.html", "/simulator.html?d=tiny", "/changes.html", "/suggest.html", "/404.html"])
def test_pages_load_clean(browser, origin, path):
    """Checks each page loads under the deployed CSP with no console or script errors and no failed same-origin requests. Covers the static pages, gallery.js, simulator.js and their imports; this test is not itself tested."""
    page, problems = open_page(browser, origin, path)
    page.wait_for_timeout(1200)
    assert problems == []
    if path == "/":
        hrefs = page.eval_on_selector_all('a', 'as => as.map(a => a.getAttribute("href"))')
        assert not any(h in ("help/", "/help/", "ask.html") for h in hrefs)
        assert sum("blob/main/docs/getting-started.md" in h for h in hrefs) == 2


def test_gallery_cards_set_downloads(browser, origin):
    """Checks the cards show date and length pills and the Data line, that the Length and Text selects set what Open in simulator opens and what Download fetches, starting on SOS labels with painted text the choice, and that a single-length movie and a still keep a plain Download link and no selects, and that only a dataset with a NOAA catalog link shows it. Covers gallery.js card, versions.js versionPicker and the pace wording; this test is not itself tested."""
    page, problems = open_page(browser, origin, "/")
    cards = page.locator(".card")
    assert cards.count() == 3
    tiny, second, still = cards.nth(0), cards.nth(1), cards.nth(2)
    assert tiny.locator(".pills .badge").all_inner_texts() == ["1 Jan - 2 Jan 2026"]
    assert tiny.locator(".source").inner_text() == "Data: Test source"
    assert tiny.locator(".source a").get_attribute("href") == "https://example.com/source"
    length, text = tiny.get_by_label("Length"), tiny.get_by_label("Text")
    sim, dl = tiny.locator(".actions a.primary"), tiny.locator(".actions a.btn:not(.primary)")
    assert length.locator("option").all_inner_texts() == ["1 s · 0.5 s/day", "3 s · 1.5 s/day"]
    assert text.locator("option").all_inner_texts() == ["SOS labels, fixed on the sphere", "Painted into the picture"]
    state = lambda: (sim.get_attribute("href"), dl.get_attribute("href").rsplit("/", 1)[1], dl.inner_text())
    assert text.input_value() == "labels", "SOS labels by default"
    assert state() == ("simulator.html?d=tiny", "tiny_labels_256x128.zip", "Download")
    assert tiny.locator(".poster a").get_attribute("href") == "simulator.html?d=tiny"
    length.select_option("3")
    assert state() == ("simulator.html?d=tiny&s=3", "tiny_3s_labels_256x128.zip", "Download")
    text.select_option("painted")
    assert state() == ("simulator.html?d=tiny&s=3&text=painted", "tiny_3s_256x128.zip", "Download")
    assert tiny.locator(".poster a").get_attribute("href") == "simulator.html?d=tiny&s=3&text=painted"
    length.select_option("1")
    assert state() == ("simulator.html?d=tiny&text=painted", "tiny_256x128.zip", "Download")
    assert tiny.locator(".catalog").count() == 0 and still.locator(".catalog").count() == 0
    assert second.locator(".catalog a").inner_text() == "In NOAA's SOS Data Catalog"
    assert second.locator(".catalog a").get_attribute("href") == "https://sos.noaa.gov/catalog/datasets/second/"
    for c, pills in ((second, ["1 s loop"]), (still, ["Still image"])):
        assert c.locator(".pills .badge").all_inner_texts() == pills and c.locator("select").count() == 0
        assert c.locator(".actions a.btn:not(.primary)").inner_text() == "Download"
    assert still.locator(".play").count() == 0
    assert problems == []


def test_flat_preview_plays_with_captions(browser, origin):
    """Checks the play button swaps in a playing preview with its labels as captions pinned to the top, that changing the version while it plays swaps in that version's preview and labels, and starting another preview pauses the first. Covers gallery.js playFlat and addCaptions and captions.js in a real browser; this test is not itself tested."""
    page, problems = open_page(browser, origin, "/")
    cards = page.locator(".card")
    cards.nth(0).locator(".play").click()
    first = cards.nth(0).locator("video")
    first.evaluate("v => new Promise(r => { const t = () => v.currentTime > 0.3 ? r() : setTimeout(t, 50); t(); })")
    track = first.evaluate("v => { const t = v.textTracks[0]; return { mode: t.mode, cues: t.cues.length, line: t.cues[0].line,"
                           " text: t.cues[0].text, active: [...t.activeCues].map(c => c.text) }; }")
    assert track["mode"] == "showing" and track["cues"] == 30 and track["line"] == 0 and track["text"] == "Label 0"
    assert track["active"] and track["active"][0].startswith("Label "), "the default, SOS labels, plays first"
    cards.nth(0).get_by_label("Length").select_option("3")
    cards.nth(0).get_by_label("Text").select_option("painted")
    swapped = cards.nth(0).locator("video")
    swapped.evaluate("v => new Promise(r => { const t = () => v.currentTime > 0.1 && v.textTracks[0]?.cues?.length ? r() : setTimeout(t, 50); t(); })")
    assert swapped.evaluate("v => [new URL(v.src).pathname, v.textTracks[0].cues[0].text]") == ["/datasets/tiny/3s/preview.mp4", "Three 0"]
    first = swapped
    cards.nth(1).locator(".play").click()
    cards.nth(1).locator("video").evaluate("v => new Promise(r => { const t = () => v.currentTime > 0.2 ? r() : setTimeout(t, 50); t(); })")
    assert first.evaluate("v => v.paused")
    assert problems == []


def canvas_pixels(page):
    """Return the simulator's sphere canvas as it looks now, as a BGR array, with the controls over it masked out. Helper for the label tests; not itself tested."""
    page.wait_for_timeout(400)   # let a few animation frames draw what was just changed
    png = page.locator("#globe").screenshot(mask=[page.locator(".controls"), page.locator("#status")])
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)


def label_box(page):
    """Return the bounding box (x0, y0, x1, y1) of what the Labels button adds to the paused sphere, by drawing it with labels on and off, and leave labels on. Helper for test_simulator_labels_on_the_sphere; not itself tested."""
    toggle = page.locator("#labels-toggle")
    assert toggle.get_attribute("aria-pressed") == "true"
    on = canvas_pixels(page)
    toggle.click()
    off = canvas_pixels(page)
    toggle.click()
    ys, xs = np.nonzero(np.abs(on.astype(int) - off.astype(int)).max(axis=2) > 40)
    assert len(xs) > 20, "the labels drew nothing"
    return (xs.min(), ys.min(), xs.max(), ys.max()), off


def test_simulator_labels_on_the_sphere(browser, origin):
    """Checks the painted version (?text=painted) starts with its labels off and the default, SOS labels, with them on, as their playlists say; that the label is drawn on the sphere's front below the equator, follows the frames, stays put while the picture turns by Spin, a sideways drag or the arrow keys, moves when an up-and-down drag changes the viewing height, and still shows the last frame's line at the end of the movie. Covers simulator.js showLabel, setLabels and turn, attachControls, Globe.setLabel and the label shader against a real WebGL sphere; this test is not itself tested."""
    page, problems = open_page(browser, origin, "/simulator.html?d=tiny&text=painted")
    toggle, text = page.locator("#labels-toggle"), page.locator("#label-text")
    page.wait_for_function("() => document.getElementById('time').textContent !== '0:00 / 0:00'", timeout=15000)
    assert toggle.get_attribute("aria-pressed") == "false" and text.text_content() == ""
    toggle.click()
    page.wait_for_function("() => document.getElementById('label-text').textContent.startsWith('Frame ')", timeout=15000)
    page.goto(origin + "/simulator.html?d=tiny", wait_until="networkidle")
    page.wait_for_function("() => document.getElementById('label-text').textContent.startsWith('Label ')", timeout=15000)
    first = text.text_content()
    page.wait_for_function("t => document.getElementById('label-text').textContent !== t", arg=first, timeout=15000)
    page.locator("#play").click()                       # pause, so only the labels and the spin change the picture
    (x0, y0, x1, y1), off = label_box(page)
    h, w = off.shape[:2]
    assert abs((x0 + x1) / 2 - w / 2) < w * 0.05 and (y0 + y1) / 2 > h / 2 and x1 - x0 > y1 - y0
    # Spin turns the picture about 15 degrees, which would carry a label drawn on it about 70 px. Glyph edges over a
    # bright background add less to the on/off difference, so the box is compared by its centre, within a few pixels.
    centre = lambda b: ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    page.locator("#spin").click()
    page.wait_for_timeout(3000)
    page.locator("#spin").click()
    box, turned = label_box(page)
    assert np.abs(turned.astype(int) - off.astype(int)).mean() > 2, "the picture didn't turn"
    assert np.hypot(*np.subtract(centre(box), centre((x0, y0, x1, y1)))) < 8, "the label moved with the picture"
    canvas = page.locator("#globe").bounding_box()
    cx, cy = canvas["x"] + canvas["width"] / 2, canvas["y"] + canvas["height"] / 2

    def drag(dx, dy):
        """Drag across the sphere in ten steps from its centre. Helper; not itself tested."""
        page.mouse.move(cx, cy)
        page.mouse.down()
        for step in range(1, 11):
            page.mouse.move(cx + dx * step / 10, cy + dy * step / 10)
            page.wait_for_timeout(40)
        page.mouse.up()

    # A sideways drag, and the arrow keys, turn the picture as a presenter does: the label stays where it is.
    before = turned
    for move in (lambda: drag(60, 0), lambda: [page.keyboard.press("ArrowRight") for _ in range(3)]):
        move()
        moved, after = label_box(page)
        assert np.abs(after.astype(int) - before.astype(int)).mean() > 2, "the picture didn't turn"
        assert np.hypot(*np.subtract(centre(moved), centre(box))) < 8, "the label moved with the picture"
        before = after
    # An up-and-down drag looks from higher: the whole sphere moves on screen, its labels with it.
    drag(0, 40)
    looked, _ = label_box(page)
    assert abs(centre(looked)[1] - centre(box)[1]) > 10, "the label didn't move with the view"
    # The end of the movie, where SOS holds for lastdwell: the label must keep the last frame's line, not go blank.
    # A MutationObserver records every blank moment, however brief, instead of polling for one.
    page.locator("#play").click()
    page.evaluate("""() => { window.blanks = []; const c = document.getElementById('label-text');
        new MutationObserver(() => { if (!c.textContent.trim()) window.blanks.push(c.textContent); })
          .observe(c, { childList: true, characterData: true, subtree: true });
        const s = document.getElementById('scrub'); s.value = s.max; s.dispatchEvent(new Event('input')); }""")
    page.wait_for_timeout(1500)
    assert page.evaluate("() => window.blanks") == [] and text.text_content().startswith("Label ")
    assert problems == []


def test_simulator_switches_versions(browser, origin):
    """Checks the simulator opens the version a card link names, shows the same Length and Text selects, and switching plays that version's preview and labels from the same place, with labels on for the SOS-labels version, recording it in the address, where the default, SOS labels, needs no text=; a dataset without versions hides the selects, and a still image, which has no labels, shows the Labels button dimmed and off. Covers simulator.js playVersion and loadGallery with versions.js in a real browser; this test is not itself tested."""
    page, problems = open_page(browser, origin, "/simulator.html?d=tiny&s=3&text=painted")
    toggle = page.locator("#labels-toggle")
    page.wait_for_function("() => !document.getElementById('labels-toggle').disabled", timeout=15000)
    toggle.click()                                      # the painted version ships its labels hidden
    page.wait_for_function("() => document.getElementById('label-text').textContent.startsWith('Three ')", timeout=15000)
    length, text = page.locator("#versions").get_by_label("Length"), page.locator("#versions").get_by_label("Text")
    assert length.input_value() == "3" and text.input_value() == "painted"
    assert page.locator("#ds-downloads a").all_inner_texts() == ["tiny_3s_256x128.zip"]
    page.locator("#play").click()                       # pause, so the place to keep is fixed
    page.evaluate("() => { const s = document.getElementById('scrub'); s.value = String(s.max * 0.5); s.dispatchEvent(new Event('input')); }")
    page.wait_for_function("() => document.getElementById('label-text').textContent === 'Three 15'", timeout=15000)
    text.select_option("labels")
    page.wait_for_function("() => document.getElementById('label-text').textContent === 'Both 15'", timeout=15000)
    assert page.evaluate("() => location.search") == "?d=tiny&s=3"
    assert page.locator("#play").inner_text() == "Play" and toggle.get_attribute("aria-pressed") == "true"
    assert page.locator("#ds-downloads a").all_inner_texts() == ["tiny_3s_labels_256x128.zip"]
    page.locator("#dataset").select_option("second")
    page.wait_for_function("() => location.search === '?d=second'")
    assert page.locator("#versions").is_hidden()
    page.locator("#dataset").select_option("still")      # a still image has no labels, as on a sphere
    page.wait_for_function("() => document.getElementById('labels-toggle').disabled", timeout=15000)
    assert toggle.get_attribute("aria-pressed") == "false"
    assert float(toggle.evaluate("b => getComputedStyle(b).opacity")) < 1, "a Labels button with nothing to show looks off"
    assert problems == []


def test_whats_new_lists_visitor_changes(browser, origin):
    """Checks the What's new page lists every version newest first with its date, its number linking to its release notes and its lines tagged by kind; the home page shows the latest three lines, dated, with a link to the page; every site page's nav links What's new; and a phone-width page doesn't scroll sideways. Covers changes.js renderAll, renderLatest and init against the built site; the list's source is tested by test_changes.py."""
    page, problems = open_page(browser, origin, "/changes.html")
    page.wait_for_selector("#changes .change")
    heads = page.locator("#changes .change h2")
    assert [" ".join(h.split()) for h in heads.all_inner_texts()] == ["24 Nov 2026 v0.2.0", "2 Nov 2026 v0.1.0"]
    assert heads.first.locator("a.ver").get_attribute("href") == "https://example.org/v0.2.0"
    assert page.locator("#changes .change").first.locator("li").all_inner_texts() == [
        "New dataset Tiny joins the gallery.", "Simulator Labels on the sphere."]
    assert page.locator('nav a[aria-current="page"]').inner_text() == "What's new"
    page.goto(origin + "/", wait_until="networkidle")
    home = page.locator("#whats-new")
    home.wait_for(state="visible")
    assert home.locator("li").all_inner_texts() == ["24 Nov 2026 New dataset Tiny joins the gallery.",
                                                    "24 Nov 2026 Simulator Labels on the sphere.",
                                                    "2 Nov 2026 Gallery Cards play their previews."]
    assert home.locator("a").get_attribute("href") == "changes.html"
    for path in ("/", "/simulator.html"):
        page.goto(origin + path, wait_until="networkidle")
        assert page.locator('nav a[href="changes.html"]').inner_text() == "What's new"
    phone = browser.new_page(viewport={"width": 390, "height": 844})
    phone.goto(origin + "/changes.html", wait_until="networkidle")
    phone.wait_for_selector("#changes .change")
    assert phone.evaluate("document.documentElement.scrollWidth") <= 390
    phone.close()
    assert problems == []


SMALLEST_TEXT = """() => {
  let min = [99, ''];
  for (const e of document.querySelectorAll('body *')) {
    if (!e.offsetParent || e.matches('.sr-only, .ask-sr, .ask-hd') || e.closest('[aria-hidden="true"]')) continue;
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    const px = parseFloat(getComputedStyle(e).fontSize);
    if (px < min[0]) min = [px, e.tagName.toLowerCase() + '.' + e.className + ' ' + e.textContent.trim().slice(0, 20)];
  }
  return min;
}"""


@pytest.mark.parametrize("path", ["/", "/simulator.html?d=tiny", "/changes.html", "/suggest.html", "/404.html"])
def test_no_text_is_smaller_than_14px(browser, origin, path):
    """Checks every visible line of text on each site page is at least 14 px, the floor set for older readers (design/v0/v0.5.3.md). Covers site.css's sizes against the built pages; Help's are checked by test_home_ask_box_hands_the_question_to_help."""
    page, problems = open_page(browser, origin, path)
    page.wait_for_timeout(800)
    px, where = page.evaluate(SMALLEST_TEXT)
    assert px >= 14 - 0.05, f"{path}: {px}px at {where}"
    assert problems == []


def test_suggest_form(browser, origin):
    """Checks the Suggest a dataset form: seven licences with Other asking for a link, a missing field named and focused before anything is posted, the honeypot off screen and out of the tab order, a valid suggestion posted as JSON to /api/suggest with the fill-time stamp and an empty honeypot and answered with the thank-you, and a 429 shown in the server's words with the form kept; no sideways scroll at 390 px. Covers suggest.html and suggest.js against a stand-in API; the API itself is tested by infra/test/suggest.test.mjs."""
    page, problems = open_page(browser, origin, "/suggest.html")
    posted = []

    def answer(status, body):
        """Answer the form's POST with a canned status and body, recording what was sent. Helper; not itself tested."""
        def handler(route):
            posted.append(json.loads(route.request.post_data))
            route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
        return handler

    page.route("**/api/suggest", answer(200, {"ok": True}))
    radios = page.locator('#s-licences input[type="radio"]')
    assert radios.count() == 7 and page.locator("#s-licence-url-row").is_hidden()
    page.get_by_label("Other").check()
    assert page.locator("#s-licence-url-row").is_visible()
    page.locator('button[type="submit"]').click()
    assert page.locator("#s-status").inner_text().startswith("Give the data")
    assert page.locator("#s-url").get_attribute("aria-invalid") == "true"
    assert page.evaluate("document.activeElement.id") == "s-url" and posted == []
    hp = page.locator("#s-website")
    assert hp.get_attribute("tabindex") == "-1" and hp.bounding_box()["x"] < 0
    assert page.locator(".hp").get_attribute("aria-hidden") == "true"
    page.locator("#s-url").fill("https://data.example.org/quakes.csv")
    page.get_by_label("CC BY 4.0").check()
    assert page.locator("#s-licence-url-row").is_hidden()
    page.locator("#s-shows").fill("Every earthquake since 1900, sized by magnitude.")
    page.locator("#s-email").fill("pat@example.org")
    page.locator("#s-agree").check()
    page.locator('button[type="submit"]').click()
    page.locator("#s-thanks").wait_for(state="visible")
    assert page.locator("#suggest").is_hidden() and len(posted) == 1
    sent = posted[0]
    assert {k: sent[k] for k in ("url", "licence", "shows", "email", "agree", "website")} == {
        "url": "https://data.example.org/quakes.csv", "licence": "CC BY 4.0",
        "shows": "Every earthquake since 1900, sized by magnitude.", "email": "pat@example.org", "agree": True, "website": ""}
    assert isinstance(sent["shown_at"], (int, float)) and sent["shown_at"] > 0
    page.goto(origin + "/suggest.html", wait_until="networkidle")
    page.unroute("**/api/suggest")
    page.route("**/api/suggest", answer(429, {"error": "That's the most suggestions we take from one place in an hour."}))
    page.locator("#s-url").fill("https://data.example.org/b.csv")
    page.get_by_label("I don't know").check()
    page.locator("#s-shows").fill("Rivers.")
    page.locator("#s-agree").check()
    page.locator('button[type="submit"]').click()
    page.wait_for_function("() => document.getElementById('s-status').textContent.includes('in an hour')")
    assert page.locator("#suggest").is_visible() and page.locator("#s-thanks").is_hidden()
    phone = browser.new_page(viewport={"width": 390, "height": 844})
    phone.goto(origin + "/suggest.html", wait_until="networkidle")
    assert phone.evaluate("document.documentElement.scrollWidth") <= 390
    phone.close()
    assert [p for p in problems if "429" not in p] == []   # the 429 was asked for


def test_counts_views_and_downloads(browser, origin):
    """Checks counting is off unless config.json turns it on; when on, a page view sends its path and the page it came from, even from a browser sending Global Privacy Control, and a Download click sends its dataset and version (here SOS labels), with no cookie set and nothing else about the visitor sent. Covers count.js with gallery.js's and versions.js's marks on the Download link, against a stand-in /api/hit; the counter itself is tested in sos-site's infra/test/metrics.test.mjs."""
    hits = []

    def track(page):
        """Record every hit a page sends, answering 204 as the counter does. Helper; not itself tested."""
        page.route("**/api/hit", lambda r: (hits.append(json.loads(r.request.post_data)), r.fulfill(status=204)))

    off = browser.new_page()
    track(off)
    off.goto(origin + "/", wait_until="networkidle")
    off.wait_for_timeout(500)
    assert hits == [], "the fixture's config.json leaves counting off"
    off.close()

    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.add_init_script("Object.defineProperty(navigator, 'globalPrivacyControl', { get: () => true });")
    problems = watch(page, origin)
    track(page)
    page.route("**/config.json", lambda r: r.fulfill(status=200, content_type="application/json",
                                                     body=json.dumps({"askProjects": ["sos"], "count": True})))
    page.route("https://github.com/**", lambda r: r.fulfill(status=204))   # the zip itself isn't fetched
    page.goto(origin + "/", wait_until="networkidle")
    page.wait_for_timeout(500)
    assert page.evaluate("navigator.globalPrivacyControl") is True
    assert hits == [{"kind": "view", "path": "/", "ref": ""}], "counted like any browser, signals or not"
    tiny = page.locator(".card").nth(0)
    tiny.get_by_label("Text").select_option("labels")
    tiny.locator(".actions a.btn:not(.primary)").click()
    page.wait_for_timeout(500)
    assert hits[-1] == {"kind": "download", "dataset": "tiny", "version": "labels"}
    page.locator('nav a[href="changes.html"]').click()
    page.wait_for_url("**/changes.html")
    page.wait_for_timeout(800)
    assert hits[-1] == {"kind": "view", "path": "/changes.html", "ref": f"{origin}/"}
    assert page.context.cookies() == []
    assert problems == []
    page.close()


def test_checks_are_not_counted(browser, origin):
    """Checks a page the smoke check opens, with counting on, sends its view but has it answered in the browser, so it never reaches the counter and nothing fails. Covers tools/smoke.py uncounted; this test is not itself tested."""
    page = browser.new_page()
    problems = watch(page, origin)
    uncounted(page)
    page.route("**/config.json", lambda r: r.fulfill(status=200, content_type="application/json",
                                                     body=json.dumps({"askProjects": ["sos"], "count": True})))
    answered = []
    page.on("response", lambda r: answered.append(r.status) if r.url.endswith("/api/hit") else None)
    page.goto(origin + "/", wait_until="networkidle")
    page.wait_for_timeout(500)
    assert answered == [204], "the view was sent, and answered in the browser"
    assert problems == []
    page.close()


def test_download_urls_cover_every_choice(origin):
    """Checks the smoke check's lists cover each dataset's own downloads, every length in both text styles, and every version's preview and labels, all of which the built site serves. Covers tools/smoke.py download_urls and preview_paths; this test is not itself tested."""
    import urllib.request
    with urllib.request.urlopen(origin + "/datasets.json") as r:
        manifest = json.load(r)
    names = [u.rsplit("/", 1)[1] for u in download_urls(manifest)]
    assert names == sorted(["second_256x128.zip", "still_256x128.zip", "tiny_256x128.zip", "tiny_256x128_h264.zip",
                            "tiny_3s_256x128.zip", "tiny_3s_labels_256x128.zip", "tiny_labels_256x128.zip"])
    paths = preview_paths(manifest)
    assert paths == sorted([*(f"datasets/tiny/{v}{f}" for v in ("", "3s/", "labels/", "3s_labels/") for f in ("labels.txt", "preview.mp4")),
                            "datasets/second/labels.txt", "datasets/second/preview.mp4"])
    for p in paths:
        with urllib.request.urlopen(f"{origin}/{p}") as r:
            assert r.status == 200


def test_home_ask_box_hands_the_question_to_help(browser, origin_ask, origin):
    """Checks the home page shows Ask & Answer's box beside "Read the help", its only button, with no errors and its Ask button drawn as the site's .btn, that asking takes the reader to /help/#ask=<question>, that Help takes the question out of the address and shows the desk layout's panel with no text under 14 px, before the answer and in the error state the refusal leaves, its heading kept only for screen readers by the frame's showHeading = false, which site.toml sets, and its question box the home page's width, and that a build without Ask & Answer has no box. Covers js/ask.js, the pinned box() and the help layout under the deployed CSPs; the API refuses localhost, so no question is really asked."""
    url, _ = origin_ask
    page, problems = open_page(browser, url, "/")
    box = page.locator("#ask-box.ask-box")
    box.wait_for(state="visible")
    home_width = box.evaluate("e => Math.round(e.getBoundingClientRect().width)")
    assert box.locator("input").count() == 1 and box.locator("button").inner_text() == "Ask"
    look = """e => { const s = getComputedStyle(e); return [s.borderRadius, s.backgroundColor, s.borderTopColor, s.color,
      s.fontFamily, s.fontSize, s.fontWeight, s.letterSpacing, s.paddingLeft]; }"""
    assert box.locator("button").evaluate(look) == page.locator(".cta a.btn").evaluate(look)
    height = "e => Math.round(e.getBoundingClientRect().height)"
    heights = [x.evaluate(height) for x in (page.locator(".cta a.btn"), box.locator("input"), box.locator("button"))]
    assert len(set(heights)) == 1, f"Read the help, the field and Ask are one height: {heights}"
    radius = "e => getComputedStyle(e).borderRadius"
    radii = [x.evaluate(radius) for x in (page.locator(".cta a.btn"), box.locator("input"), box.locator("button"))]
    assert len(set(radii)) == 1, f"Read the help, the field and Ask have one corner radius: {radii}"
    assert page.locator(".cta a.btn").all_inner_texts() == ["Read the help"]
    assert page.locator('link[href="ask/ask-panel.css"]').count() == 1
    assert problems == []
    seen = []
    page.on("framenavigated", lambda f: seen.append(f.url) if f == page.main_frame else None)
    box.locator("input").fill("How do I make a movie longer?")
    box.locator("button").click()
    page.wait_for_url("**/help/**")
    page.wait_for_function("() => !location.hash", timeout=10000)
    assert any(u.endswith("/help/#ask=How%20do%20I%20make%20a%20movie%20longer%3F") for u in seen), seen
    assert page.locator(".ask-panel").count() >= 1
    # Help reads at the site's size: no text under 14 px, and the panel's heading off screen but there for screen readers.
    page.wait_for_selector("main .idx a")
    px, where = page.evaluate(SMALLEST_TEXT)
    assert px >= 14 - 0.05, f"help: {px}px at {where}"
    # The API refuses localhost, so the question ends in the panel's error state: its Try again is 14 px too.
    page.locator(".ask-panel .ask-retry").first.wait_for(state="visible", timeout=20000)
    px, where = page.evaluate(SMALLEST_TEXT)
    assert px >= 14 - 0.05, f"help after the refusal: {px}px at {where}"
    heading = page.locator(".ask-panel .ask-hd")
    # With HELP_FRAME's showHeading = false; that the live site.toml sets it too is tested in sos-site.
    assert heading.count() == 1 and heading.evaluate("e => e.getBoundingClientRect().height") <= 1
    # Help's question box is the home page's width on a wide screen (design/v0/v0.5.4.md).
    help_width = page.locator(".ask-panel .ask-askform").evaluate("e => Math.round(e.getBoundingClientRect().width)")
    assert help_width == home_width == 720, (help_width, home_width)
    plain, _ = open_page(browser, origin, "/")
    assert plain.locator("#ask-box").count() == 0 and plain.locator('link[href="ask/ask-panel.css"]').count() == 0


def small_panel_rules(css: str, base_px: float = 17) -> set[str]:
    """Return each panel selector with a fixed font-size under 14 px at the site's 17 px, from a stylesheet's text; a size written with --ask-min-size isn't fixed. Helper for test_pinned_panel_honours_the_minimum; checked there against the real pinned file."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    small = set()
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        m = re.search(r"font-size:\s*([0-9.]+)(em|rem|px)\b", body)
        if m and float(m[1]) * (1 if m[2] == "px" else base_px) < 14 - 0.05:
            small |= {" ".join(s.split()) for s in selectors.split(",") if s.strip().startswith(".ask-")}
    return small


def test_pinned_panel_honours_the_minimum(origin_ask):
    """Checks the pinned Ask & Answer panel writes every size under 1em with its --ask-min-size floor and has no fixed size under 14 px at the site's 17 px, and that both sos-forge stylesheets that hold the panel (Help's head and the home page's) set that floor to 14 px; so no state of the panel shows smaller text, and a pin that adds a fixed small size fails here. Covers help-head.html, site.css and the pinned ask-panel.css; the sizes as drawn are measured by test_home_ask_box_hands_the_question_to_help."""
    import urllib.request
    url, _ = origin_ask
    with urllib.request.urlopen(f"{url}/ask/ask-panel.css") as r:
        css = r.read().decode()
    assert "var(--ask-min-size" in css and small_panel_rules(css) == set()
    for f in ("help-head.html", "css/site.css"):
        assert re.search(r"--ask-min-size:\s*14px", (site.REPO_ROOT / "site" / f).read_text()), f


def video_file(path, source):
    """Write a 1-second H.264 MP4 from an ffmpeg lavfi source, as a camera's app might export it. Helper for test_simulator_plays_a_360_video; not itself tested."""
    from sosforge.encode import find_ffmpeg
    subprocess.run([find_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", source,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_simulator_plays_a_360_video(browser, origin, tmp_path):
    """Checks a 360 video opened from this device plays on the sphere: its name and size fill the panel, the gallery's dataset and address are cleared, and the sphere shows the video's colour, with no warning; a video that isn't 2:1 plays with a warning that says so, and a file the browser can't decode says what to do; nothing is counted or fetched. Covers simulator.js openVideo, leaveGallery and start's onMeta and cantPlay against real decoding; video360.js's checks are tested by video360.test.mjs, and a dropped file by hand."""
    red = video_file(tmp_path / "Harbour at dawn.mp4", "color=c=red:s=512x256:d=1:r=30")
    flat = video_file(tmp_path / "flat.mp4", "testsrc=s=320x180:d=1:r=30")
    (tmp_path / "broken.mp4").write_bytes(b"not a video" * 100)
    page, problems = open_page(browser, origin, "/simulator.html?d=tiny")
    hits = []
    page.on("request", lambda r: hits.append(r.url) if "/api/" in r.url else None)
    page.wait_for_function("() => document.getElementById('time').textContent !== '0:00 / 0:00'", timeout=15000)
    page.set_input_files("#video-file", str(red))
    page.wait_for_function("() => document.querySelector('#ds-settings td')?.textContent === '512×256'", timeout=15000)
    assert page.inner_text("#ds-name") == "Harbour at dawn" and "isn’t uploaded" in page.inner_text("#ds-desc")
    assert page.locator("#ds-settings th").all_inner_texts() == ["Size", "Speed"]
    assert page.input_value("#dataset") == "" and "?" not in page.url and page.is_hidden("#versions")
    assert page.is_hidden("#status") and page.is_visible("#transport")
    page.wait_for_timeout(600)
    img = canvas_pixels(page)
    h, w = img.shape[:2]
    b, g, r = (int(x) for x in img[h // 2 - 10:h // 2 + 10, w // 2 - 10:w // 2 + 10].reshape(-1, 3).mean(axis=0))
    assert r > 150 and g < 60 and b < 60, (b, g, r)
    page.set_input_files("#video-file", str(flat))
    page.wait_for_selector("#status:not([hidden])", timeout=15000)
    assert "320×180, not the 2:1 frame" in page.inner_text("#status")
    page.set_input_files("#video-file", str(tmp_path / "broken.mp4"))
    page.wait_for_function("() => document.getElementById('status').textContent.includes('can’t play that video')", timeout=15000)
    assert "as H.264" in page.inner_text("#status") and hits == []
    assert problems == [], problems
    page.close()


def test_admin_sends_a_test(browser, tmp_path):
    """Checks sos admin's page in Chrome: an opened draft offers "Send a test to" the test address beside the real send, which stays off while replies wouldn't be stored; the test sends the edited email to the test address only, says nothing was filed, and leaves the editor open; and without a test address the button is off. Covers admin.html's editor over the real server with fake ports; real SES delivery is checked by hand."""
    from sosforge import noaa
    from sosforge.admin import Admin, Config, serve as serve_admin
    from test_admin import Fake
    from test_noaa import SITE
    (tmp_path / "site.toml").write_text(SITE)
    fake = Fake()
    admin = Admin(Config(address="sos@example.org", name="Pat Maker", bucket="b", prefix="mail/sos/",
                         domain="sos.example.org", site_toml=tmp_path / "site.toml", test_to="tester@example.net"), fake.ports())
    srv = serve_admin(admin, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        page, problems = open_page(browser, url, "/")
        page.click("#ds-gr button:has-text('Draft a submission')")
        page.wait_for_selector("#body-gr")
        body = admin.draft("gr")["body"] + "\nThe 1820s start nearly level."
        page.fill("#body-gr", body)
        assert page.is_disabled("#ds-gr button:has-text('Send to sos.support@noaa.gov')")
        page.click("#ds-gr button:has-text('Send a test to tester@example.net')")
        page.wait_for_selector("#ds-gr .note:has-text('Test sent to tester@example.net')")
        assert "still unsent" in page.inner_text("#ds-gr .note") and page.is_visible("#body-gr")
        assert len(fake.sent) == 1 and fake.sent[0][2:] == (["tester@example.net"], [])
        assert "nearly level" in fake.sent[0][0].decode()
        admin.cfg.test_to = ""
        page.click("#refresh")
        page.click("#ds-gr button:has-text('Draft a submission')")
        page.wait_for_selector("#ds-gr button:has-text('Send a test to me')")
        assert page.is_disabled("#ds-gr button:has-text('Send a test to me')")
        assert problems == []
        page.close()
    finally:
        srv.shutdown()


def test_admin_offers_catalog_link_once_sent(browser, tmp_path):
    """Checks sos admin's page offers "Record catalog link" only once a dataset has a thread, and "Change catalog link" wherever a link is already recorded: none on an unsent dataset, then the button once its stored copy arrives. Covers admin.html's section over the real server with fake ports; recording a link is tested by test_admin.py."""
    from datetime import datetime, timezone

    from sosforge.admin import Admin, Config, serve as serve_admin
    from test_admin import Fake
    from test_noaa import SITE, raw
    (tmp_path / "site.toml").write_text(SITE)
    fake = Fake()
    admin = Admin(Config(address="sos@example.org", name="Pat Maker", bucket="b", prefix="mail/sos/",
                         domain="sos.example.org", site_toml=tmp_path / "site.toml"), fake.ports())
    srv = serve_admin(admin, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        page, problems = open_page(browser, f"http://127.0.0.1:{srv.server_address[1]}", "/")
        page.wait_for_selector("#ds-gr button:has-text('Draft a submission')")
        assert page.locator("#ds-gr button:has-text('catalog link')").count() == 0
        assert page.locator("#ds-aurora button").all_inner_texts() == ["Draft a submission", "Change catalog link"]
        fake.mail["mail/sos/1"] = raw("Pat Maker <sos@example.org>", "Dataset for the SOS Data Catalog: Getting Richer",
                                      datetime(2026, 11, 27, tzinfo=timezone.utc), "<a@example.org>", dataset="gr")
        page.click("#refresh")
        page.wait_for_selector("#ds-gr button:has-text('Record catalog link')")
        assert page.locator("#ds-gr button").all_inner_texts() == ["Draft a reply", "Record catalog link"]
        assert problems == []
        page.close()
    finally:
        srv.shutdown()


def test_admin_follows_a_restart_but_not_over_a_draft(browser, tmp_path):
    """Checks sos admin's page in Chrome reloads itself when the server's build changes, as after it restarts itself, keeping the same token; and that with a draft open it shows the updated notice and keeps the draft until it's cancelled, then reloads. Covers admin.html's build poll over the real server with fake ports, changing srv.build in place of a restart; the restart is tested by test_reload.py."""
    from sosforge.admin import Admin, Config, serve as serve_admin
    from test_admin import Fake
    from test_noaa import SITE
    (tmp_path / "site.toml").write_text(SITE)
    admin = Admin(Config(address="sos@example.org", name="Pat Maker", bucket="b", prefix="mail/sos/",
                         domain="sos.example.org", site_toml=tmp_path / "site.toml"), Fake().ports())
    srv = serve_admin(admin, 0, build="b1")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        page, problems = open_page(browser, f"http://127.0.0.1:{srv.server_address[1]}", "/")
        page.wait_for_selector("#ds-gr button:has-text('Draft a submission')")
        page.evaluate("window.notReloaded = true")
        srv.build = "b2"
        page.wait_for_function("() => window.notReloaded === undefined && BUILD === 'b2'", timeout=10000)
        page.wait_for_selector("#ds-gr button:has-text('Draft a submission')")
        assert page.evaluate("TOKEN") == srv.token and page.is_hidden("#updated")
        page.click("#ds-gr button:has-text('Draft a submission')")
        page.wait_for_selector("#body-gr")
        page.fill("#body-gr", "a draft in progress")
        page.evaluate("window.notReloaded = true")
        srv.build = "b3"
        page.wait_for_selector("#updated", state="visible", timeout=10000)
        page.wait_for_timeout(3500)   # one more poll: still not reloaded over the draft
        assert page.evaluate("window.notReloaded") is True and page.input_value("#body-gr") == "a draft in progress"
        page.click("#ds-gr button:has-text('Cancel')")
        page.wait_for_function("() => window.notReloaded === undefined && BUILD === 'b3'", timeout=10000)
        assert problems == []
        page.close()
    finally:
        srv.shutdown()


def test_admin_checks_for_mail_and_spares_an_open_draft(browser, tmp_path):
    """Checks sos admin's page says when it last checked, and that Refresh and its own check each minute bring new mail into every dataset except one whose draft is open, which keeps its text and notes the new mail until the draft is cancelled; and that the catalog link form can be cancelled. Covers admin.html's load, render and redraw over the real server with fake ports, with Chrome's clock run forward for the minute's check; the visibility rule is exercised by hand."""
    from datetime import datetime, timezone

    from sosforge.admin import Admin, Config, serve as serve_admin
    from test_admin import Fake
    from test_noaa import SITE, raw
    (tmp_path / "site.toml").write_text(SITE)
    fake = Fake()
    admin = Admin(Config(address="sos@example.org", name="Pat Maker", bucket="b", prefix="mail/sos/",
                         domain="sos.example.org", site_toml=tmp_path / "site.toml"), fake.ports())
    srv = serve_admin(admin, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def stored(n, slug):
        """A stored copy of a submission for slug, as the receipt rule keeps it. Helper; not itself tested."""
        return raw("Pat Maker <sos@example.org>", f"Dataset for the SOS Data Catalog: {slug}",
                   datetime(2026, 11, 27, 12, n, tzinfo=timezone.utc), f"<m{n}@example.org>", dataset=slug)

    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.clock.install()
        problems = watch(page, url)
        page.goto(url + "/", wait_until="networkidle")
        page.wait_for_selector("#checked:has-text('Checked ')")
        assert page.inner_text("#refresh") == "Refresh"
        page.click("#ds-gr button:has-text('Draft a submission')")
        page.wait_for_selector("#body-gr")
        page.fill("#body-gr", "a draft in progress")
        fake.mail["mail/sos/1"], fake.mail["mail/sos/2"] = stored(1, "gr"), stored(2, "aurora")
        page.click("#refresh")
        page.wait_for_selector("#ds-aurora ul.thread li")
        assert page.input_value("#body-gr") == "a draft in progress", "the open draft is left as it was"
        assert page.is_visible("#ds-gr .newmail") and page.locator("#ds-gr ul.thread li").count() == 0
        page.click("#ds-gr button:has-text('Cancel')")
        page.wait_for_selector("#ds-gr ul.thread li")
        assert page.locator("#ds-gr .newmail").count() == 0
        assert page.locator("#ds-gr button").all_inner_texts() == ["Draft a reply", "Record catalog link"]
        fake.mail["mail/sos/3"] = stored(3, "aurora")
        page.clock.fast_forward(61000)   # the page's own check, a minute on
        page.wait_for_function("() => document.querySelectorAll('#ds-aurora ul.thread li').length === 2")
        page.click("#ds-aurora button:has-text('Change catalog link')")
        page.wait_for_selector("#catalog-aurora")
        page.click("#ds-aurora button:has-text('Cancel')")
        page.wait_for_selector("#catalog-aurora", state="detached")
        assert problems == []
        page.close()
    finally:
        srv.shutdown()
