"""What a check of a built sos-forge site looks at, in headless Chrome or in its datasets.json.

tests/test_browser.py uses these against a local build. sos-site's smoke check, the one run against the live site
after each deploy, uses them from its pinned checkout of this repo (design/v0/v0.9.21.md).
"""
from __future__ import annotations


def watch(page, origin: str) -> list[str]:
    """Record a page's console errors, script errors and failed or 4xx/5xx same-origin requests into a list that fills as the page runs. Tested by tests/test_browser.py::test_watch_catches_errors and every page test there."""
    problems: list[str] = []
    page.on("console", lambda m: problems.append(f"console {m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(f"script error: {e}"))
    page.on("response", lambda r: problems.append(f"HTTP {r.status} {r.url}")
            if r.status >= 400 and r.url.startswith(origin) else None)
    page.on("requestfailed", lambda r: problems.append(f"failed {r.url}: {r.failure}")
            if r.url.startswith(origin) and "ERR_ABORTED" not in str(r.failure) else None)
    return problems


def uncounted(page) -> None:
    """Answer the page's anonymous counts (POST /api/hit, design/v0/v0.7.0.md) in the browser, so a check never counts as a visitor. Tested by tests/test_browser.py::test_checks_are_not_counted."""
    page.route("**/api/hit", lambda route: route.fulfill(status=204))


def download_urls(manifest: dict) -> list[str]:
    """Return every download a gallery offers: each dataset's own, and each length's in both text styles. Tested by tests/test_browser.py::test_download_urls_cover_every_choice."""
    urls = []
    for d in manifest.get("datasets", []):
        urls += [x["url"] for x in d.get("downloads", [])]
        for length in d.get("lengths", []):
            urls += [x["url"] for x in length.get("downloads", [])]
            if length.get("labels"):
                urls.append(length["labels"]["url"])
    return sorted(set(urls))


def preview_paths(manifest: dict) -> list[str]:
    """Return the site paths of every version's browser preview and labels, the files the cards and the simulator play. Tested by tests/test_browser.py::test_download_urls_cover_every_choice."""
    paths = []
    for d in manifest.get("datasets", []):
        for length in d.get("lengths", []):
            for p in (length.get("previews") or {}).values():
                paths += [x for x in (p.get("video"), p.get("labels")) if x]
    return sorted(set(paths))
