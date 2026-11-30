"""Tests for sos bundle (sosforge/bundle.py): playlists and READMEs read, release zips named and filled, and browser previews made."""
from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path

import pytest

from sosforge import bundle
from sosforge.encode import find_ffmpeg
from sosforge.recipe import RecipeError

README = """# T

## Credits

- NASA Black Marble, via NASA GIBS
- © OpenStreetMap contributors

## Licences

- Contains OpenStreetMap data (ODbL 1.0).

## Settings
"""


def make_dataset(folder: Path, codec: str = "libx264", name: str = "Tiny") -> Path:
    """Write a dataset folder with a 1-second 256x128 video, its playlist, a README and labels. Test helper; not itself tested."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = folder.name
    data = f"{stem}_256x128.mp4"
    subprocess.run([find_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=s=256x128:d=1:r=30", "-c:v", codec, "-pix_fmt", "yuv420p", str(folder / data)], check=True)
    (folder / "playlist.sos").write_text(f"name = {name}\ndescription = {{{{ A test. Credits: X. }}}}\ndata = {data}\nfps = 30\n")
    (folder / "README.md").write_text(README)
    (folder / "labels.txt").write_text("".join(f"Frame {i}\n" for i in range(30)))
    return folder


def test_parse_playlist_and_readme():
    """Checks playlist values parse to numbers and joined descriptions, and README credit and licence bullets are read. Covers parse_playlist and readme_lists; this test is not itself tested."""
    p = bundle.parse_playlist("name = Moon\ndescription = {{ One\n two }}\nfps = 30\ntiltx = 6.68\n# x\nnope\n")
    assert p == {"name": "Moon", "description": "One two", "fps": 30, "tiltx": 6.68}
    lists = bundle.readme_lists(README + "\n## Credits\n\n- (none declared)\n")
    assert lists["credits"] == ["NASA Black Marble, via NASA GIBS", "© OpenStreetMap contributors"]
    assert lists["licences"] == ["Contains OpenStreetMap data (ODbL 1.0)."]


def test_bundle_names_zips_and_previews(tmp_path):
    """Checks release zips are named by size and codec and hold their folder, a slug with no built folders is refused, and a preview is H.264 with a poster while an MPEG-4 source is refused unless any_codec. Covers bundle, media_info and make_preview; this test is not itself tested."""
    dist = tmp_path / "dist"
    make_dataset(dist / "tiny", codec="mpeg4")
    make_dataset(dist / "tiny_h264", name="Tiny (H.264)")
    for folder, data in (("tiny", "tiny_256x128.mp4"), ("tiny_h264", "tiny_256x128_h264.mp4")):
        (dist / folder / f"{folder}_256x128.mp4").rename(dist / folder / data)
        pl = dist / folder / "playlist.sos"
        pl.write_text(pl.read_text().replace(f"data = {folder}_256x128.mp4", f"data = {data}"))
    zips = bundle.bundle("tiny", dist)
    assert [z.name for z in zips] == ["tiny_256x128.zip", "tiny_256x128_h264.zip"]
    with zipfile.ZipFile(zips[1]) as z:
        assert sorted(z.namelist()) == ["tiny_h264/README.md", "tiny_h264/labels.txt", "tiny_h264/playlist.sos",
                                        "tiny_h264/tiny_256x128_h264.mp4"]
    with pytest.raises(RecipeError, match="no built folders"):
        bundle.bundle("missing", dist)
    ff = find_ffmpeg()
    made = bundle.make_preview(dist / "tiny_h264" / "tiny_256x128_h264.mp4", tmp_path / "p", 2048, ff)
    assert made["preview"] == "preview.mp4" and made["width"] == 256 and made["duration_s"] == pytest.approx(1, abs=0.1)
    assert bundle.media_info(tmp_path / "p" / "preview.mp4", ff)["codec"] == "h264" and (tmp_path / "p" / "poster.jpg").exists()
    with pytest.raises(RecipeError, match="H.264 folder"):
        bundle.make_preview(dist / "tiny" / "tiny_256x128.mp4", tmp_path / "q", 2048, ff)


def test_web_bundle_per_version(tmp_path):
    """Checks sos bundle writes a browser preview zip per version, H.264 at the asked width with its labels and playlist, from the H.264 folder when there is one, else transcoded from MPEG-4. Covers bundle's web zips and web_bundle; a site publishing them is sos-site's to test."""
    dist = tmp_path / "dist"
    make_dataset(dist / "tiny_h264", name="Tiny (H.264)")
    for folder, codec, word in (("tiny_3s", "mpeg4", "Three"), ("tiny_3s_h264", "libx264", "Three"),
                                ("tiny_labels", "mpeg4", "Label"), ("tiny_3s_labels", "mpeg4", "Both")):
        make_dataset(dist / folder, codec=codec, name=folder)
        (dist / folder / "labels.txt").write_text("".join(f"{word} {i}\n" for i in range(30)))
    webs = sorted(z.name for z in bundle.bundle("tiny", dist, web_width=128) if z.name.endswith("_web.zip"))
    assert webs == ["tiny_3s_labels_web.zip", "tiny_3s_web.zip", "tiny_labels_web.zip"]
    with zipfile.ZipFile(dist / "tiny_3s_web.zip") as z:
        assert sorted(z.namelist()) == ["tiny_3s_web/labels.txt", "tiny_3s_web/playlist.sos", "tiny_3s_web/preview.mp4"]
        assert "name = tiny_3s_h264" in z.read("tiny_3s_web/playlist.sos").decode()
    with zipfile.ZipFile(dist / "tiny_labels_web.zip") as z:
        z.extractall(tmp_path / "x")
    labels = tmp_path / "x" / "tiny_labels_web"
    info = bundle.media_info(labels / "preview.mp4", find_ffmpeg())
    assert info["codec"] == "h264" and info["width"] == 128 and (labels / "labels.txt").read_text().startswith("Label 0\n")
