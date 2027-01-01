# sos-forge

Build [NOAA Science On a Sphere](https://sos.noaa.gov) datasets from open data with a short recipe file.

A recipe says *what* to show (a basemap, points, GPS tracks, a sunlit planet), *how* to time it, and what the
presenter panel says. `sos build` does everything else:

- fetches and caches the data
- renders seamless 2:1 equirectangular frames in parallel
- encodes an SOS-compatible MP4 or still image
- verifies the result: alignment, the ±180° seam, frame count, B-frames and colour tags
- writes a deployable folder with `playlist.sos` and a README

```bash
uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -e ".[dev]"
source .venv/bin/activate

sos list                                   # bundled + local recipes
sos new "Coffee Shops"                     # scaffold recipes/coffee_shops/ with a sample CSV
sos build coffee_shops --preview           # 1024x512 in seconds -> dist/coffee_shops_preview/
sos build coffee_shops                     # 4096x2048 -> dist/coffee_shops/
sos still lunar_phases 180 --preview       # one PNG for a quick look
sos check where_the_world_plays            # fetch data + run checks, no rendering
sos build getting_richer --seconds 120     # another length -> dist/getting_richer_120s/
sos bundle where_the_world_plays           # zip every built folder, length and browser preview for a Release
sos recredit cities_growing dist/cities_growing_*.zip --out recredited   # new credits, licence notes and --as-of line into built zips, no rendering
```

Deploy by copying `dist/<slug>/` to `/shared/sos/media/site-custom/<slug>/` on the SOS machine (the generated
README has the exact commands and checksums).

## The site

sos.stevenpenza.com shows the published datasets: a gallery, a simulator that plays each on a virtual sphere, and
Help built from `docs/` by Ask & Answer. Its pages, their builder and the deployment live in a private repo, sos-site,
which builds the site from a pinned sos-forge tag (design/v0/v0.9.0.md, v0.9.22.md, v0.9.56.md). From here it takes the
datasets' release zips, the recipes' dates, the docs Help shows and the For visitors lines below. A change to the site
alone, Help's look and settings included, is made and noted there.

## Bundled recipes

| Recipe | Output | Data |
|---|---|---|
| `lunar_phases` | 24 s loop: the Sun circles the tidally locked Moon over 29.5 days, with relief shading and cast shadows | NASA SVS CGI Moon Kit (LRO LROC + LOLA) |
| `where_the_world_plays` | 36 s loop spotlighting where eight sports are played | OpenStreetMap via Overpass (ODbL) |
| `aurora_forecast` | Still image: NOAA's aurora forecast over the real day and night at build time, named with its date | NOAA SWPC OVATION (public domain) |
| `getting_richer` | 40 s, 1820 to 2022: average income per person in every country, on a log colour scale with a legend | Maddison Project Database 2023 via Our World in Data (CC BY 4.0); Natural Earth |
| `living_longer` | 30 s, 1950 to 2023: life expectancy at birth in every country, with a legend | UN WPP (CC BY 3.0 IGO), through Our World in Data (CC BY 4.0); Natural Earth |
| `cities_growing` | 22 s, 1975 to 2030: about 11,700 urban centres glowing by population, with projections marked | GHSL Urban Centre Database R2024A, European Commission JRC (CC BY 4.0) |
| `week_of_earthquakes` | Still image: every earthquake of M4.5 or more in the 7 days before the build, over the seafloor, named with its date | USGS earthquake feed (public domain) |
| `day_of_fires` | Still image: every fire detected from orbit in the 24 hours before the build, named with its date | NASA FIRMS, VIIRS on NOAA-20 and NOAA-21 |
| `where_people_live` | Still image: how many people live where, 8.2 billion in 2025, on a log scale with a legend | GHS-POP R2023A, European Commission JRC (CC BY 4.0) |
| `magnetic_field_strength` | Still image: how strong Earth's magnetic field is at the surface in 2027, with a legend, both magnetic poles and the weak patch over South America and the South Atlantic | World Magnetic Model 2025, NOAA and the British Geological Survey (public domain); Natural Earth |
| `planet_mercury`, `planet_venus`, `planet_earth`, `planet_mars`, `planet_jupiter`, `planet_saturn`, `planet_uranus`, `planet_neptune` | Still images: one map of each planet, with nothing drawn on it | NASA, USGS and Hubble's OPAL program (CC BY 4.0) |
| `pluto`, `ganymede` | Still images: one map each of the dwarf planet Pluto and Jupiter's moon Ganymede, with nothing drawn on it | NASA and USGS |
| `jupiter_auroras` | Still image: Jupiter's auroras over its dimmed clouds, ultraviolet at both poles in violet and infrared at the north in gold, with nothing written on it | NASA's Juno, Webb (J. Nichols et al., CC BY 4.0) and Cassini |
| `my_activities` | Still image: your GPS tracks glowing on the globe, with a zoomed inset | Your own GPX/TCX/FIT files (e.g. a fitness app's bulk export) |
| `my_360_video` | Your 360 camera's video as a movie, as long as the clip, with its title as SOS labels | Your own stitched 360 video |

## A recipe in 20 lines

```toml
[dataset]
name = "Coffee Shops"
description = "Shown to presenters in the SOS playlist."
output = "texture"                 # or "movie" with an [animation] table
credits = ["My survey data"]

[[layers]]
type = "basemap"
name = "black_marble"              # NASA night lights via GIBS; or blue_marble, path = "x.jpg", color = "#000000"
brightness = 0.5

[[layers]]
type = "points"
source = { type = "csv", path = "data/places.csv" }
weight = "visitors"
color = "#ffb000"

[hud]
title = "Coffee Shops"
subtitle = "{count:,} places"
```

See [docs/recipe-reference.md](docs/recipe-reference.md) for every option, the layer and source types, HUD templates, and how to add
custom layers in a `recipe.py`.

## How it works

- **Projection.** Pixel centres map to lon = ((x+0.5)/W)·360−180 and lat = 90−((y+0.5)/H)·180. Lon 0 sits at X = W/2.
  Every blur and resample wraps across ±180° so there is no seam.
- **Glow on a sphere.** Point and track density uses a Gaussian with a fixed size on the ground. Its horizontal
  width grows as 1/cos(lat), so dots stay round on the globe at every latitude.
- **Linear light.** Layers composite in linear light and are encoded to sRGB once.
- **Presenter HUD.** Panels are drawn flat and warped onto the sphere through a gnomonic projection, so text isn't
  stretched by latitude. They repeat at configurable longitudes so both sides of the globe can read them.
- **Caching.** Each layer's heavy arrays are cached per resolution and input fingerprint in `build/`. Downloads are
  cached in `~/.cache/sosforge` (override with `$SOSFORGE_CACHE`).
- **Parallelism.** Spawned worker processes memory-map the caches, and a bounded queue feeds ffmpeg.
- **SOS encoding.** Each movie is rendered once and encoded twice:
  - **Primary, `dist/<slug>/`:** MPEG-4 Part 2 at 50 Mbps for 4K (never below 25), as NOAA's content guide
    recommends. The guide warns that H.264 can cause errors in some SOS versions.
  - **Variant, `dist/<slug>_h264/`:** H.264 Main, CRF 18, with BT.709 tags, so a site can compare both on its
    sphere.

  Both are yuv420p with no B-frames, a keyframe every second, and `+faststart`. Use `--codec mpeg4` to build only
  one, or set `[encode] codecs` in a recipe.
- **SOS labels.** Every animation also carries `labels.txt`, one line of text per frame. SOS can draw it as fixed
  labels around the sphere: set `[hud] mode = "labels"`, or switch them on from the iPad.

## Credits and licences

Every dataset carries the credits and licence notes its sources require, in its `playlist.sos` description and
its README. [docs/data-sources.md](docs/data-sources.md) lists the sources the bundled recipes use. Downloads are
cached in `~/.cache/sosforge`, and OpenStreetMap queries are cached for 30 days so a rebuild doesn't repeat them.

## Development and releases

```bash
git config core.hooksPath tools/hooks   # once per clone: blob-size and scope-doc pre-commit gate
cp .env.example .env.local              # tokens live here (gitignored); `sos` loads it
pytest
```

- Commits go straight to `main` with the subject `vX.Y.Z: <one sentence>.`
- Every version has a scope doc at `design/v<major>/vX.Y.Z.md` saying what the version decides, what it doesn't,
  and how it was tested. The doc is committed with its code and bumped by hand in `pyproject.toml` and
  `sosforge/meta.py`. The pre-commit hook refuses code without a scope doc.
- **What's new** on the site lists each released version's `## For visitors` section: bullets of the form
  `- <Kind>: <what a visitor would notice>`, where Kind is New dataset, Updated dataset, Gallery, Simulator or Privacy.
  sos-site won't build with any other word there, so `tests/test_visitor_lines.py` refuses one here first.
  It is public and nothing filters it, so write only high-level changes a visitor sees on the site or the sphere.
  Leave out sos-forge's own features, private tools, Help, README, credit and docs wording, and formatting: text
  sizes, spacing, colours and widths. Leave the section out when nothing is left. A version shows once its tag
  exists, dated by the tag.
- Pushes to `main` only run tests (`.github/workflows/test.yml`).
- **Only a pushed tag releases**:
  ```bash
  git tag -a v0.1.0 -m "v0.1.0: <one sentence>"
  git push origin v0.1.0
  ```
  `release.yml` then runs `tools/release.sh` in the `production` environment. It refuses an unscoped or mismatched
  tag, then tests, builds and creates the GitHub Release.
- **While GitHub Actions can't**, push the tag and run `python3 tools/by_hand.py release vX.Y.Z`, which runs the same
  script on this computer. `rehearse` in place of `release` builds everything and publishes nothing.
- **Rendered datasets go on a data release first**, on this repo, so sos-site's deploy can download them:
  `sos bundle <slug>`, then `gh release create data-YYYY-MM <zips>`, then list them in sos-site's `site.toml`. A
  `data-*` tag deploys nothing. Extra lengths are built with `sos build <slug> --seconds N`, bundled by the same
  `sos bundle`, and listed as `lengths = [N, ...]`. For every length and text style other than the standard one,
  `sos bundle` also writes `<version>_web.zip`: a 2048-wide H.264 preview with its `labels.txt`, which the cards and
  the simulator play. Upload those too. sos-site's build refuses to deploy a download, length or preview that its
  release doesn't hold.
- **Help's docs reach Ask & Answer only through sos-site's release.** After the site deploys, it uploads the pinned
  tag's docs with the pinned `corpus.py` and its own upload key. A docs change is live on Help once a version holding it is released here and sos-site
  moves its pin to it.

MIT licence. Built for NOAA SOS sites, museums and science centres.
