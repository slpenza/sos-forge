"""Tests for drafting NOAA catalog submissions and filing the mail that follows (sosforge/noaa.py)."""
from __future__ import annotations

import email.utils

import pytest

from sosforge import noaa

SENDER = {"address": "sos@example.org", "name": "Pat Maker"}
REL = "https://github.com/o/r/releases/download/data-1"
f = lambda n: {"label": n, "url": f"{REL}/{n}"}  # noqa: E731
MOVIE = {
    "slug": "gr", "name": "Getting Richer", "kind": "movie", "width": 4096, "height": 2048, "duration_s": 40.4,
    "source_fps": 30.0,
    # As datasets.json carries them: the dataset-level `labels` is the simulator's labels.txt path, and a painted
    # version's playlist hides its labels.
    "labels": "datasets/gr/labels.txt",
    "playlist": {"description": "Average income per person. Credits: NASA Blue Marble; Maddison Project.",
                 "labelvisible": "false"},
    "credits": ["NASA Blue Marble, via NASA Global Imagery Browse Services (GIBS), part of NASA's ESDIS",
                "Maddison Project Database 2023; Our World in Data (CC BY 4.0)"],
    "sources": [{"label": "Maddison Project Database 2023", "url": "https://example.com/maddison"}],
    "downloads": [f("gr_4k.zip"), f("gr_4k_h264.zip")],
    "lengths": [
        {"seconds": 20, "default": False, "downloads": [f("gr_20s_4k.zip")], "labels": f("gr_20s_labels_4k.zip")},
        {"seconds": 40, "default": True, "downloads": [f("gr_4k.zip"), f("gr_4k_h264.zip")], "labels": f("gr_labels_4k.zip")},
        {"seconds": 101, "default": False, "downloads": [f("gr_101s_4k.zip")], "labels": f("gr_101s_labels_4k.zip")},
    ],
}
STILL = {"slug": "aurora", "name": "Aurora Forecast", "kind": "texture", "width": 4096, "height": 2048,
         "playlist": {"description": "NOAA's forecast."}, "credits": ["NOAA Space Weather Prediction Center, OVATION aurora forecast"], "sources": [],
         "downloads": [f("aurora_4k.zip")], "lengths": []}


def test_draft_follows_noaa_checklist():
    """Checks a submission draft goes to NOAA's catalog address with the description (without the appended credits), no notable features, the credits, the files under a heading giving their format, and a simulator link, with nothing left to fill when every source's terms are known; and that a [[...]] line is caught until it is filled. Covers draft, description_of, format_of, files_of, length_text and unfilled; whether NOAA likes the wording is not tested."""
    d = noaa.draft(MOVIE, "https://sos.example.org/", SENDER)
    assert d["to"] == "sos.support@noaa.gov" and d["subject"] == "Dataset for the SOS Data Catalog: Getting Richer"
    body = d["body"]
    for heading in ("Description", "Credits", "Licences",
                    "Files (4096 × 2048, MPEG-4 Part 2 at 30 fps as recommended; each zip holds the dataset and its playlist.sos)"):
        assert f"\n{heading}\n" in body
    assert "Average income per person." in body and "Credits: NASA" not in body
    assert "Notable" not in body and "Also rendered" not in body, "the files say what lengths there are"
    assert "Dataset Source: Maddison Project Database 2023 (https://example.com/maddison)" in body
    assert "Visualization Developer: Pat Maker (https://sos.example.org)" in body
    assert "Dataset Developer" not in body and "Contact:" not in body and "sos-forge" not in body.split("Licences")[0], \
        "credits name the person, once, and the email says nothing of the tool before its licences"
    assert "carry them:\n- NASA Blue Marble, via NASA Global Imagery Browse Services (GIBS), part of NASA's ESDIS\n" \
           "- Maddison Project Database 2023; Our World in Data (CC BY 4.0)\n" in body
    zips = [line for line in body.split("playlist.sos)\n")[1].split("\n\n")[0].splitlines() if line.startswith("- ")]
    assert len(zips) == len(set(zips)) == 3 and zips[0] == f"- Text painted on: {REL}/gr_4k.zip", "the recommended length's zips, once"
    assert "Also available at 20 s and 1 min 41 s.\n" in body and "(recommended)" not in body
    assert "I'd like to offer \"Getting Richer\" (40 seconds) for the SOS Data Catalog" in body, "the length, in the first sentence"
    assert [noaa.length_words(x) for x in (36, 60, 101, 120, 135, 1)] == \
        ["36 seconds", "1 minute", "1 minute 41 seconds", "2 minutes", "2 minutes 15 seconds", "1 second"]
    assert "https://sos.example.org/simulator.html?d=gr" in body
    assert noaa.unfilled(body) == [], "nothing to fill when every source's terms are known"
    assert noaa.unfilled(body + "\n[[a line to fill]]") == ["[[a line to fill]]"]
    still = noaa.draft(STILL, "https://sos.example.org", SENDER)["body"]
    assert "\nFiles (a 4096 × 2048 image; each zip holds the dataset and its playlist.sos)\n" in still and "movie" not in still.lower()
    assert "\"Aurora Forecast\" (a still image) for the SOS Data Catalog" in still
    assert "Dataset Source: NOAA Space Weather Prediction Center" in still
    assert [noaa.length_text(s) for s in (40.4, 60, 101, 0)] == ["40 s", "1 min", "1 min 41 s", "0 s"]



def test_files_offer_the_recommended_length():
    """Checks the draft's files are the recommended length's, whose length the first sentence gives, each line naming its version before its link, with the dataset's own downloads once, then one line naming the other lengths shortest first; a still or single-length dataset is its lines alone, a painted movie without a labels choice names its files as the movie, and one whose only text is shown SOS labels (Where the World Plays since v0.9.15) names them as SOS labels. Covers files_of and text_only_as_labels; how NOAA reads the list is not tested."""
    assert noaa.files_of(MOVIE) == [
        f"- Text painted on: {REL}/gr_4k.zip", f"- Text painted on, H.264: {REL}/gr_4k_h264.zip",
        f"- Text as SOS labels: {REL}/gr_labels_4k.zip",
        "Also available at 20 s and 1 min 41 s.",
    ]
    assert noaa.files_of(STILL) == [f"- Image: {REL}/aurora_4k.zip"]
    # Single-style lengths carry `labels: null`, as site.py's length_entries writes them, beside the dataset's path.
    plain = {**MOVIE, "lengths": [{"seconds": 40, "default": True, "downloads": MOVIE["downloads"], "labels": None}]}
    assert noaa.files_of(plain) == [f"- Movie: {REL}/gr_4k.zip", f"- Movie, H.264: {REL}/gr_4k_h264.zip"]
    shown = {**MOVIE, "playlist": {**MOVIE["playlist"], "labelvisible": "true"},
             "lengths": [{**x, "labels": None} for x in MOVIE["lengths"]]}
    assert noaa.files_of(shown) == [
        f"- Text as SOS labels: {REL}/gr_4k.zip", f"- Text as SOS labels, H.264: {REL}/gr_4k_h264.zip",
        "Also available at 20 s and 1 min 41 s.",
    ]
    assert noaa.text_only_as_labels(shown) and not noaa.text_only_as_labels(MOVIE)
    assert not noaa.text_only_as_labels({**shown, "labels": None}), "shown labels need a labels.txt to show"
    three = {**MOVIE, "lengths": [*MOVIE["lengths"], {"seconds": 10, "default": False, "downloads": []}]}
    assert noaa.files_of(three)[-1] == "Also available at 10 s, 20 s and 1 min 41 s."


def test_draft_failures_name_the_dataset():
    """Checks every shape the manifest gives a dataset drafts without failing, and that one which can't be drafted comes back as one line naming its slug and the error. Covers draft_failures; that tools/smoke.py prints its lines is not tested."""
    plain = {**MOVIE, "slug": "plain", "lengths": [{**x, "labels": None} for x in MOVIE["lengths"]]}
    shown = {**plain, "slug": "shown", "playlist": {**MOVIE["playlist"], "labelvisible": "true"}}
    assert noaa.draft_failures([MOVIE, STILL, plain, shown], "https://sos.example.org") == []
    broken = {k: v for k, v in STILL.items() if k != "name"}
    assert noaa.draft_failures([MOVIE, broken], "https://sos.example.org") == ["aurora: KeyError: 'name'"]


def test_description_gives_the_pace():
    """Checks the Description ends with how long each step shows at the recommended length, rounded as the gallery's pace is, in seconds or one second, and says nothing of a pace for a still or a movie without one. Covers pace_sentence and its place in draft; the gallery's own rounding is tested by lengths.test.mjs."""
    sport = {**MOVIE, "per": {"unit": "sport", "count": 10}}
    body = noaa.draft(sport, "https://sos.example.org", SENDER)["body"]
    assert "\nDescription\nAverage income per person. Each sport shows for 4 seconds.\n" in body
    assert noaa.pace_sentence({**MOVIE, "per": {"unit": "year", "count": 202}}) == "Each year shows for 0.2 seconds."
    assert noaa.pace_sentence({**MOVIE, "per": {"unit": "day", "count": 40}}) == "Each day shows for 1 second."
    assert noaa.pace_sentence({**MOVIE, "per": {"unit": "step", "count": 3}}) == "Each step shows for 13 seconds."
    assert noaa.pace_sentence(MOVIE) == "" and noaa.pace_sentence({**STILL, "per": {"unit": "day", "count": 2}}) == ""


def test_draft_states_each_sources_terms():
    """Checks the draft's Licences section gives each source's terms once, even when two credits share a source, and nothing else, that a credit naming OWID and the UN or Maddison data it republishes gets both, and that a credit no known source matches, or a dataset without credits, leaves a [[...]] line that holds the send. Covers terms and its place in draft; whether the terms are still current is not tested (docs/data-sources.md records when they were checked)."""
    body = noaa.draft(MOVIE, "https://sos.example.org", SENDER)["body"]
    assert body.split("\nLicences\n")[1].split("\n\n")[0].splitlines() == [
        "- NASA background imagery, via GIBS: not copyrighted; NASA asks to be credited.",
        "- Our World in Data: CC BY 4.0; the data it republishes keeps its original source's terms, and both are cited.",
        "- Maddison Project Database: CC BY 4.0; shown in graphical form it asks for its original papers to be cited, "
        "which its source sheet lists, doi:10.34894/INZBF2.",
    ]
    gibs = ", via NASA Global Imagery Browse Services (GIBS), part of NASA's ESDIS"
    assert len(noaa.terms([f"NASA Blue Marble{gibs}", f"NASA Black Marble{gibs}"], "movie")) == 1
    owid = "- Our World in Data: CC BY 4.0; the data it republishes keeps its original source's terms, and both are cited."
    un = "UN World Population Prospects: CC BY 3.0 IGO; credit the UN Population Division."
    for living in ("Riley (2005); Zijdeman et al. (2015); HMD (2025); UN WPP (2024) – with major processing by Our "
                   "World in Data; Our World in Data (CC BY 4.0)",   # the zips published in data-2026-11
                   "UN WPP (2024) – with major processing by Our World in Data; Our World in Data (CC BY 4.0)"):
        assert noaa.terms([living], "movie") == [owid[2:], un]
    maddison = noaa.terms(["Bolt and van Zanden – Maddison Project Database 2023 – with minor processing by Our World "
                           "in Data; Our World in Data (CC BY 4.0)"], "movie")   # Getting Richer's published credit
    assert maddison[0] == owid[2:] and maddison[1].startswith("Maddison Project Database: CC BY 4.0; ") and len(maddison) == 2
    odd = noaa.draft({**MOVIE, "credits": [*MOVIE["credits"], "A Local Survey"]}, "https://sos.example.org", SENDER)
    assert "[[Terms of use for: A Local Survey]]" in noaa.unfilled(odd["body"])
    assert noaa.terms([], "movie") == ["[[Terms of use for this dataset's data]]"]


def test_osm_terms_name_the_work():
    """Checks the OpenStreetMap terms call a movie's draft a movie and a still's an image, the only terms that name the work, with the credit and its copyright page. Covers terms' `work` and how draft picks it from the dataset's kind; whether NOAA reads it as intended is not tested."""
    from sosforge.sources import overpass
    osm = "OpenStreetMap data: ODbL 1.0; the {} is a Produced Work and keeps the credit \"© OpenStreetMap contributors\" with openstreetmap.org/copyright."
    for d, work in ((MOVIE, "movie"), (STILL, "image")):
        body = noaa.draft({**d, "credits": [overpass.ATTRIBUTION]}, "https://sos.example.org", SENDER)["body"]
        assert body.split("\nLicences\n")[1].split("\n\n")[0].splitlines() == [f"- {osm.format(work)}"]
    assert [t for t in noaa.TERMS if "{" in t[2]] == [t for t in noaa.TERMS if t[0] == "OpenStreetMap"]


def test_every_bundled_source_has_terms():
    """Checks every credit line the bundled sources, basemaps and recipes write matches a known source's terms, so none of their submissions starts with a [[Terms ...]] line. Covers TERMS against the sources' own credit strings; a source added without terms fails here."""
    import tomllib
    from pathlib import Path

    from sosforge import basemaps
    from sosforge.sources import aurora, firms, ghsl, overpass, regions, usgs
    credits = [basemaps.basemap_credit(n) for n in basemaps.BASEMAPS]
    credits += [aurora.ATTRIBUTION, firms.ATTRIBUTION, ghsl.ATTRIBUTION, ghsl.POP_ATTRIBUTION, overpass.ATTRIBUTION,
                usgs.ATTRIBUTION, regions.NATURAL_EARTH_CREDIT, f"Riley (2005); {regions.OWID_CREDIT}"]
    recipes = Path(__file__).resolve().parents[1] / "recipes"
    credits += [c for p in sorted(recipes.glob("*/recipe.toml"))
                for c in tomllib.loads(p.read_text()).get("dataset", {}).get("credits", [])]
    assert len(credits) >= 12 and [t for t in noaa.terms(credits, "movie") if t.startswith("[[")] == []


def test_message_is_marked_and_threaded():
    """Checks a sent email is from the sending address under its name, to NOAA, carries the dataset's slug, has a Message-ID on the sender's domain, answers a filed message with In-Reply-To and References built from its References, or its In-Reply-To when it has none, and carries the test mark only when asked. Covers message; how SES rewrites the Message-ID is not tested."""
    m = noaa.message(SENDER, noaa.NOAA_ADDRESS, "Hi", "Body\n", "gr")
    assert m["From"] == "Pat Maker <sos@example.org>" and m["To"] == "sos.support@noaa.gov"
    assert m[noaa.DATASET_HEADER] == "gr" and m["Message-ID"].endswith("@example.org>") and m["In-Reply-To"] is None
    assert m[noaa.TEST_HEADER] is None
    t = noaa.message(SENDER, "tester@example.net", "Hi", "Body\n", "gr", test=True)
    assert t[noaa.TEST_HEADER] == "1" and t["To"] == "tester@example.net" and t[noaa.DATASET_HEADER] == "gr"
    r = noaa.message(SENDER, noaa.NOAA_ADDRESS, "Re: Hi", "Thanks\n", "gr",
                     {"message_id": "<b@noaa.gov>", "references": ["<a@ses>"]})
    assert r["In-Reply-To"] == "<b@noaa.gov>" and r["References"] == "<a@ses> <b@noaa.gov>"
    bare = noaa.message(SENDER, noaa.NOAA_ADDRESS, "Re: Hi", "Thanks\n", "gr",
                        {"message_id": "<b@noaa.gov>", "references": [], "in_reply_to": "<a@ses>"})
    assert bare["References"] == "<a@ses> <b@noaa.gov>"


def raw(frm, subject, when, mid, *, dataset=None, reply=None, refs=None, html=False, body="Hello", suggestion=False,
        test=False):
    """Return a stored email's bytes as the receipt rule would keep it. Helper for test_mail_files_under_its_dataset; not itself tested."""
    lines = [f"From: {frm}", "To: sos@example.org", f"Subject: {subject}", f"Date: {email.utils.format_datetime(when)}",
             f"Message-ID: {mid}"]
    lines += [f"{noaa.DATASET_HEADER}: {dataset}"] if dataset else []
    lines += [f"{noaa.SUGGESTION_HEADER}: 1"] if suggestion else []
    lines += [f"{noaa.TEST_HEADER}: 1"] if test else []
    lines += [f"In-Reply-To: {reply}"] if reply else []
    lines += [f"References: {refs}"] if refs else []
    lines += ["MIME-Version: 1.0", f"Content-Type: text/{'html' if html else 'plain'}; charset=utf-8", "", body]
    return "\r\n".join(lines).encode()


def test_mail_files_under_its_dataset():
    """Checks stored mail files under its dataset: the sent copy by its mark, NOAA's reply by In-Reply-To, a reply to that reply by References, a mail naming a dataset in its subject by name, a site suggestion by its own mark even when its subject names a dataset, a test send as unfiled even though it carries a dataset's mark, and anything else as unfiled; HTML text is readable and each dataset's status follows its thread. Covers parse_mail, text_of, file_mail and status; real NOAA mail formats are not tested."""
    from datetime import datetime, timedelta, timezone
    t0 = datetime(2026, 11, 25, 15, tzinfo=timezone.utc)
    mails = [
        noaa.parse_mail(raw("Pat Maker <sos@example.org>", "Dataset for the SOS Data Catalog: Getting Richer", t0,
                            "<sent@email.amazonses.com>", dataset="gr"), "k1"),
        noaa.parse_mail(raw("SOS Support <sos.support@noaa.gov>", "RE: Dataset for the SOS Data Catalog: Getting Richer",
                            t0 + timedelta(days=2), "<r1@noaa.gov>", reply="<sent@email.amazonses.com>",
                            html=True, body="<p>Thanks &amp; welcome.</p><p>We'll review it.</p>"), "k2"),
        noaa.parse_mail(raw("Other Person <op@noaa.gov>", "Fwd: your dataset", t0 + timedelta(days=3), "<r2@noaa.gov>",
                            refs="<sent@email.amazonses.com> <r1@noaa.gov>"), "k3"),
        noaa.parse_mail(raw("Someone <a@b.c>", "About Aurora Forecast", t0 + timedelta(days=1), "<x@b.c>"), "k4"),
        noaa.parse_mail(raw("Spam <s@s.s>", "Win a prize", t0, "<s@s.s>"), "k5"),
        noaa.parse_mail(raw("SOS Forge suggestions <sos-suggest@example.org>", "Dataset suggestion: Getting Richer, by region",
                            t0 + timedelta(days=4), "<sg@example.org>", suggestion=True), "k6"),
        noaa.parse_mail(raw("Pat Maker <sos@example.org>", "Dataset for the SOS Data Catalog: Aurora Forecast",
                            t0 + timedelta(days=5), "<test@email.amazonses.com>", dataset="aurora", test=True), "k7"),
    ]
    assert mails[1]["text"] == "Thanks & welcome.\nWe'll review it." and mails[0]["dataset"] == "gr"
    filed = noaa.file_mail(mails, [MOVIE, STILL], "sos@example.org")
    assert [m["key"] for m in filed["gr"]] == ["k1", "k2", "k3"] and [m["ours"] for m in filed["gr"]] == [True, False, False]
    assert [m["key"] for m in filed["aurora"]] == ["k4"] and [m["key"] for m in filed[""]] == ["k5", "k7"]
    assert mails[6]["test"] and not mails[0]["test"]
    assert [m["key"] for m in filed[noaa.SUGGESTIONS]] == ["k6"] and mails[5]["suggestion"] and not mails[0]["suggestion"]
    assert noaa.status(filed["gr"], None) == "NOAA replied 2026-11-28"
    assert noaa.status(filed["gr"][:1], None) == "Sent 2026-11-25"
    assert noaa.status([], None) == "Not submitted"
    assert noaa.status([], "https://sos.noaa.gov/catalog/datasets/x/") == "In NOAA's SOS Data Catalog"


SITE = '''[site]
domain = "sos.example.org"

[[datasets]]
slug = "gr"    # Getting Richer
release = "data-1"
# keep this comment

[[datasets]]
slug = "aurora"
noaa_catalog = "https://sos.noaa.gov/catalog/datasets/old/"
release = "data-1"
'''


def test_set_catalog_edits_one_block():
    """Checks recording a catalog link adds the line under the dataset's slug or replaces its earlier one, leaves the other block and every comment alone, and refuses a link outside sos.noaa.gov, one with a quote, or an unknown dataset. Covers set_catalog; that site.toml then loads and the card links it are tested by test_site.py::test_lengths_and_download_checks and test_browser.py::test_gallery_cards_set_downloads."""
    t = noaa.set_catalog(SITE, "gr", "https://sos.noaa.gov/catalog/datasets/getting-richer/")
    assert 'slug = "gr"    # Getting Richer\nnoaa_catalog = "https://sos.noaa.gov/catalog/datasets/getting-richer/"\n' in t
    assert "# keep this comment" in t and 'noaa_catalog = "https://sos.noaa.gov/catalog/datasets/old/"' in t
    t2 = noaa.set_catalog(t, "aurora", "https://sos.noaa.gov/catalog/datasets/aurora/")
    assert t2.count("noaa_catalog") == 2 and "/old/" not in t2
    for url in ("https://example.com/x", 'https://sos.noaa.gov/a"b'):
        with pytest.raises(ValueError, match="starts with"):
            noaa.set_catalog(SITE, "gr", url)
    with pytest.raises(ValueError, match="no dataset nope"):
        noaa.set_catalog(SITE, "nope", "https://sos.noaa.gov/catalog/")
