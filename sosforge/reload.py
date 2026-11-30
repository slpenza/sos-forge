"""Keeping `sos site --serve` current without a manual restart (design/v0/v0.9.4.md).
It watches what it was started from: the checkout's code, pages and docs, the .env.local it read, its site.toml and
the dataset folder it builds from. Once they change and then hold still for a moment, the preview builds beside the
site it is serving and swaps the new one in, so it keeps answering through the build's minute.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import threading
from pathlib import Path
from typing import Callable, Iterable

LOG = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[1]
# What a site build is made from in the checkout. build/, dist/, tests/ and caches are left out.
SOURCES = ("sosforge", "site", "docs", "design", "recipes", "ask.lock.json", "package.json", "pyproject.toml")


def sources(*extra: Path | str | None) -> list[Path]:
    """Return the checkout's SOURCES that exist, then each extra path given, as the inputs a watch compares. Tested by test_reload.py::test_fingerprint_sees_changes_and_skips_caches."""
    return [REPO_ROOT / s for s in SOURCES if (REPO_ROOT / s).exists()] + [Path(p) for p in extra if p]


def _files(root: Path):
    """Yield the files under root in a fixed order, or root itself when it is a file, skipping dot names, __pycache__ and .pyc. Tested through fingerprint() by test_reload.py::test_fingerprint_sees_changes_and_skips_caches."""
    if root.is_file():
        yield root
        return
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__pycache__")
        for name in sorted(names):
            if not name.startswith(".") and not name.endswith(".pyc"):
                yield Path(folder) / name


def fingerprint(paths: Iterable[Path]) -> str:
    """Return a short digest of every file under the paths by name, size and modification time, where a missing path counts as absent, so any edit, checkout or new build changes it. Tested by test_reload.py::test_fingerprint_sees_changes_and_skips_caches."""
    h = hashlib.sha256()
    for root in map(Path, paths):
        if not root.exists():
            h.update(f"{root}\0absent\n".encode())
            continue
        for f in _files(root):
            try:
                st = f.stat()
            except FileNotFoundError:   # removed while we looked; the next look settles it
                continue
            h.update(f"{f}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return h.hexdigest()[:12]


def watch(paths: list[Path], on_change: Callable[[], object], interval: float = 1.0,
          stop: threading.Event | None = None) -> threading.Thread:
    """Start a daemon thread that calls on_change each time the paths' fingerprint changes and then holds still for one more interval, so a checkout or build in progress is never caught halfway. Tested by test_reload.py::test_watch_waits_for_changes_to_settle."""
    stop = stop or threading.Event()

    def run():
        seen = fingerprint(paths)
        while not stop.wait(interval):
            now = fingerprint(paths)
            if now == seen:
                continue
            while not stop.wait(interval):
                later = fingerprint(paths)
                if later == now:
                    break
                now = later
            else:
                return
            seen = now
            try:
                on_change()
            except Exception:   # a failed reaction leaves the server as it was and keeps watching
                LOG.exception("couldn't take up the change")

    thread = threading.Thread(target=run, name="sos-reload", daemon=True)
    thread.start()
    return thread


def rebuild(build: Callable[[Path], bool], out: Path) -> bool:
    """Build the site into a folder beside out, then swap it in with two renames, so a server reading out answers from the old copy until the new one is whole, and a failed build leaves out as it was. Tested by test_reload.py::test_rebuild_swaps_only_a_finished_build."""
    out = Path(out)
    nxt, old = out.with_name(out.name + ".next"), out.with_name(out.name + ".old")
    shutil.rmtree(nxt, ignore_errors=True)
    if not build(nxt) or not nxt.is_dir():
        shutil.rmtree(nxt, ignore_errors=True)
        LOG.error("the rebuild failed; still serving the previous build")
        return False
    shutil.rmtree(old, ignore_errors=True)
    if out.exists():
        out.rename(old)
    nxt.rename(out)
    shutil.rmtree(old, ignore_errors=True)
    LOG.info("rebuilt %s with the changes", out)
    return True
