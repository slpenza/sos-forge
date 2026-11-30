"""Bundling built dataset folders for a GitHub Release: `sos bundle <slug>` (design/v0/v0.2.0.md, v0.9.22.md).

It zips each version's folder, the standard ones and an H.264 copy, and a small browser preview per version (H.264
video, labels and playlist) that a site can show. The playlist and README readers here are what recredit and a site
builder read a bundle with.
"""
from __future__ import annotations

import logging
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from .encode import find_ffmpeg
from .recipe import RecipeError

LOG = logging.getLogger("sosforge.bundle")


def parse_playlist(text: str) -> dict:
    """Parse playlist.sos text into keys with numeric values as numbers and a {{ }} description joined to one line. Tested by test_bundle.py::test_parse_playlist_and_readme."""
    out: dict = {}
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip().lower(), value.strip()
        if value.startswith("{{"):
            body = value[2:]
            while "}}" not in body and i < len(lines):
                body += " " + lines[i].strip()
                i += 1
            out[key] = " ".join(body.split("}}")[0].split())
            continue
        out[key] = float(value) if re.fullmatch(r"-?\d+\.\d+", value) else int(value) if re.fullmatch(r"-?\d+", value) else value
    return out


def readme_lists(text: str) -> dict[str, list[str]]:
    """Return the bullet lists under the Credits and Licences headings of a dataset README. Tested by test_bundle.py::test_parse_playlist_and_readme."""
    out: dict[str, list[str]] = {"credits": [], "licences": []}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            title = line[3:].strip().lower()
            current = "credits" if title == "credits" else "licences" if title in ("licences", "licenses") else None
        elif current and line.startswith("- "):
            item = line[2:].strip()
            if item and not item.startswith("("):
                out[current].append(item)
    return out


def web_bundle(folder: Path, stem: str, dist: Path, width: int, ffmpeg: str) -> Path:
    """Zip a version's browser preview (preview.mp4, H.264 at most `width` wide) with its labels.txt and playlist.sos as dist/<stem>_web.zip, so the site can publish it without fetching the 4K movie. Tested by test_bundle.py::test_web_bundle_per_version."""
    pl = parse_playlist((folder / "playlist.sos").read_text())
    zpath = Path(dist) / f"{stem}_web.zip"
    with tempfile.TemporaryDirectory() as tmp:
        make_preview(folder / str(pl.get("data", "")), Path(tmp), width, ffmpeg, poster=False, any_codec=True)
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
            z.write(Path(tmp) / "preview.mp4", f"{stem}_web/preview.mp4")
            for name in ("labels.txt", "playlist.sos"):
                if (folder / name).exists():
                    z.write(folder / name, f"{stem}_web/{name}")
    LOG.info("bundled %s (%.1f MB)", zpath.name, zpath.stat().st_size / 1e6)
    return zpath


def bundle(slug: str, dist: Path, web_width: int = 2048) -> list[Path]:
    """Zip every built folder for a slug (dist/<slug>, dist/<slug>_<codec>, and the length and style variants dist/<slug>_<N>s[_labels][_<codec>]) as dist/<folder>_<size>[_<codec>].zip for a release, plus each variant's browser preview as dist/<variant>_web.zip, made from its H.264 folder when there is one. Tested by test_bundle.py::test_bundle_names_zips_and_previews, test_web_bundle_per_version and test_build.py::test_length_variant_build."""
    dist = Path(dist)
    folders = sorted(p for p in dist.glob(f"{slug}*") if p.is_dir() and (p / "playlist.sos").exists()
                     and re.fullmatch(rf"{re.escape(slug)}(_\d+s)?(_(labels|panels))?(_(h264|mpeg4))?", p.name))
    if not folders:
        raise RecipeError(f"no built folders for {slug!r} in {dist} (run sos build {slug} first)")
    out = []
    for folder in folders:
        data = parse_playlist((folder / "playlist.sos").read_text()).get("data", "")
        size = re.search(r"_(\d+k|\d+x\d+)(?:_\w+)?\.\w+$", data)
        name = folder.name + (f"_{size.group(1)}" if size else "")
        if folder.name.endswith(("_h264", "_mpeg4")) and size:
            base, codec = folder.name.rsplit("_", 1)
            name = f"{base}_{size.group(1)}_{codec}"
        zpath = dist / f"{name}.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
            for f in sorted(folder.iterdir()):
                if f.is_file():
                    z.write(f, f"{folder.name}/{f.name}")
        LOG.info("bundled %s (%.1f MB)", zpath.name, zpath.stat().st_size / 1e6)
        out.append(zpath)
    stems = sorted({re.sub(r"_(h264|mpeg4)$", "", f.name) for f in folders} - {slug})
    ffmpeg = find_ffmpeg() if stems else ""
    for stem in stems:
        source = next(p for p in (dist / f"{stem}_h264", dist / stem, dist / f"{stem}_mpeg4") if p in folders)
        out.append(web_bundle(source, stem, dist, web_width, ffmpeg))
    return out


def media_info(path: Path, ffmpeg: str) -> dict:
    """Return width, height, duration and frame rate for a video or image by reading ffmpeg's header report. Tested by test_bundle.py::test_bundle_names_zips_and_previews."""
    err = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    info: dict = {}
    m = re.search(r"Video: (\w+).*?, (\d{2,5})x(\d{2,5})", err)
    if m:
        info.update(codec=m.group(1), width=int(m.group(2)), height=int(m.group(3)))
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if m:
        info["duration_s"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r", ([\d.]+) fps", err)
    if m:
        info["fps"] = float(m.group(1))
    return info


def make_preview(src: Path, out_dir: Path, width: int, ffmpeg: str, *, poster: bool = True, any_codec: bool = False) -> dict:
    """Write a browser preview (H.264 MP4 or JPEG, at most `width` wide) and a poster JPEG unless told not to, returning their names and the source facts; any_codec lets a version's MPEG-4-only folder through. Tested by test_bundle.py::test_bundle_names_zips_and_previews and test_web_bundle_per_version."""
    out_dir.mkdir(parents=True, exist_ok=True)
    info = media_info(src, ffmpeg)
    w = min(width, info.get("width") or width)
    w -= w % 4
    scale = f"scale={w}:{w // 2}:flags=lanczos"
    is_video = src.suffix.lower() in (".mp4", ".m4v", ".mov", ".webm")
    run = lambda args: subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args], check=True)  # noqa: E731
    if is_video:
        if info.get("codec") not in (None, "h264") and not any_codec:
            raise RecipeError(f"{src.name} is {info.get('codec')}; previews need the H.264 folder (…_h264) because browsers can't play it")
        run(["-i", str(src), "-an", "-vf", f"{scale},format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "24",
             "-profile:v", "main", "-movflags", "+faststart", str(out_dir / "preview.mp4")])
        if not poster:
            return {"preview": "preview.mp4", **info}
        at = max(0.0, info.get("duration_s", 0) / 3)
        run(["-ss", f"{at:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=1280:640:flags=lanczos", "-q:v", "3",
             str(out_dir / "poster.jpg")])
        return {"preview": "preview.mp4", "poster": "poster.jpg", **info}
    run(["-i", str(src), "-vf", scale, "-q:v", "2", str(out_dir / "preview.jpg")])
    run(["-i", str(src), "-vf", "scale=1280:640:flags=lanczos", "-q:v", "3", str(out_dir / "poster.jpg")])
    return {"preview": "preview.jpg", "poster": "poster.jpg", **info}
