"""Tests for sosforge/reload.py: what sos admin and the sos site preview watch, and how each takes up a change."""
import os
import sys
import threading
import time

from sosforge import reload


def test_fingerprint_sees_changes_and_skips_caches(tmp_path):
    """Checks the fingerprint changes when a watched file is edited, added or removed, or a missing path appears, and not when only __pycache__, .pyc or dot files change; and that sources() lists the checkout's code and any extra path. Covers fingerprint, _files and sources; real checkouts are exercised by hand."""
    src = tmp_path / "src"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "a.py").write_text("x = 1\n")
    env = tmp_path / ".env.local"
    paths = [src, env]
    first = reload.fingerprint(paths)
    assert reload.fingerprint(paths) == first
    (src / "pkg" / "__pycache__").mkdir()
    (src / "pkg" / "__pycache__" / "a.cpython-313.pyc").write_bytes(b"\0")
    (src / "pkg" / "b.pyc").write_bytes(b"\0")
    (src / ".DS_Store").write_bytes(b"\0")
    (src / ".git").mkdir()
    (src / ".git" / "HEAD").write_text("ref")
    assert reload.fingerprint(paths) == first, "caches and dot files don't count"
    (src / "pkg" / "a.py").write_text("x = 22\n")
    edited = reload.fingerprint(paths)
    assert edited != first
    env.write_text("A=1\n")
    created = reload.fingerprint(paths)
    assert created != edited, "a file that appears counts"
    (src / "pkg" / "c.html").write_text("<p>")
    added = reload.fingerprint(paths)
    assert added != created
    (src / "pkg" / "c.html").unlink()
    assert reload.fingerprint(paths) == created
    listed = reload.sources(env, None)
    assert reload.REPO_ROOT / "sosforge" in listed and reload.REPO_ROOT / "site" in listed and listed[-1] == env
    assert not any(p.name in ("tests", "dist", "build") for p in listed)


def test_watch_waits_for_changes_to_settle(tmp_path):
    """Checks a watch doesn't react while files are still changing, reacts once when they hold still, reacts again to a later change, and keeps watching after its reaction fails. Covers watch with a fast interval; the 1 s default is exercised by hand."""
    f = tmp_path / "a.txt"
    f.write_text("0")
    calls = []

    def react():
        calls.append(time.monotonic())
        if len(calls) == 1:
            raise RuntimeError("the first reaction fails")

    stop = threading.Event()
    reload.watch([tmp_path], react, interval=0.1, stop=stop)
    try:
        time.sleep(0.25)
        for i in range(15):   # a write every 20 ms for 0.3 s: never still for a whole interval
            f.write_text("x" * (i + 2))
            last = time.monotonic()
            time.sleep(0.02)
        assert calls == [], "nothing while it's still changing"
        deadline = last + 2
        while not calls and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(calls) == 1 and calls[0] - last >= 0.095, "once, a whole interval after it held still"
        time.sleep(0.2)
        assert len(calls) == 1
        f.write_text("later")
        deadline = time.monotonic() + 2
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(calls) == 2, "a failed reaction doesn't end the watch"
    finally:
        stop.set()


def test_restart_checks_then_execs(monkeypatch):
    """Checks a restart that fails the import check changes nothing and doesn't exec; one that passes drops the .env.local variables, sets the kept ones and execs the same interpreter with the same command line; and that importable() passes the checkout's modules and refuses a broken one. Covers restart and importable with a fake exec; the real exec is exercised by hand."""
    monkeypatch.setenv("FROM_ENV_LOCAL", "old")
    monkeypatch.delenv(reload.TOKEN_ENV, raising=False)
    execs = []
    assert reload.restart(["FROM_ENV_LOCAL"], {reload.TOKEN_ENV: "t"}, check=lambda: False,
                          execv=lambda *a: execs.append(a)) is False
    assert execs == [] and os.environ["FROM_ENV_LOCAL"] == "old" and reload.TOKEN_ENV not in os.environ
    assert reload.restart(["FROM_ENV_LOCAL"], {reload.TOKEN_ENV: "t"}, check=lambda: True,
                          execv=lambda *a: execs.append(a)) is True
    assert execs == [(sys.executable, [sys.executable, *sys.orig_argv[1:]])]
    assert "FROM_ENV_LOCAL" not in os.environ and os.environ[reload.TOKEN_ENV] == "t"
    assert reload.importable() is True
    assert reload.importable("sosforge.no_such_module") is False


def test_rebuild_swaps_only_a_finished_build(tmp_path):
    """Checks the served folder keeps its old copy while a rebuild runs, a failed rebuild leaves it as it was with no half-built folder behind, and a finished one replaces it whole with nothing left beside it. Covers rebuild; the preview server reading the swapped folder is exercised by hand."""
    out = tmp_path / "site"
    out.mkdir()
    (out / "old.html").write_text("old")

    def broken(nxt):
        nxt.mkdir()
        (nxt / "half.html").write_text("half")
        assert (out / "old.html").is_file(), "still serving the old copy mid-build"
        return False

    assert reload.rebuild(broken, out) is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["site"] and (out / "old.html").is_file()

    def good(nxt):
        nxt.mkdir()
        (nxt / "new.html").write_text("new")
        return True

    def good_while_serving(nxt):
        assert (out / "old.html").is_file(), "still serving the old copy mid-build"
        return good(nxt)

    assert reload.rebuild(good_while_serving, out) is True
    assert sorted(p.name for p in tmp_path.iterdir()) == ["site"]
    assert [p.name for p in out.iterdir()] == ["new.html"]
    fresh = tmp_path / "fresh"
    assert reload.rebuild(good, fresh) is True and (fresh / "new.html").is_file(), "a first build needs no old copy"
