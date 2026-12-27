# Where the data comes from, and what you may do with it

Every dataset sos-forge builds is made from someone else's data, so each one carries that source's credits and
licence. This page lists every source the bundled recipes use, what its terms allow, and the credit each dataset carries.
It was last checked on 29 November 2026, against each source's own terms page.

## Sources the bundled recipes use

| Source | Used for | Terms in short | Status | Credit the dataset carries |
|---|---|---|---|---|
| NASA Scientific Visualization Studio, CGI Moon Kit | Lunar Phases | NASA imagery isn't copyrighted; credit NASA | Free to use | NASA's Scientific Visualization Studio CGI Moon Kit: LRO LROC colour and LOLA elevation |
| NASA GIBS: Black Marble, Blue Marble | The night and day Earth backgrounds, and Earth | NASA imagery isn't copyrighted; credit NASA | Free to use | NASA Black Marble or Blue Marble, via NASA Global Imagery Browse Services |
| OpenStreetMap, through the Overpass API | Where the World Plays | ODbL. A rendered image or movie is a "Produced Work" and must credit OpenStreetMap and say the data is under the ODbL; credits that can't link must print openstreetmap.org/copyright. The public Overpass server is for light use | Free to use. Queries are cached for 30 days and paced | © OpenStreetMap contributors (ODbL, openstreetmap.org/copyright), via the Overpass API |
| NOAA Space Weather Prediction Center, OVATION aurora forecast | Aurora Forecast | A US Government work, in the public domain; credit NOAA SWPC | Free to use | NOAA Space Weather Prediction Center, OVATION aurora forecast |
| Maddison Project Database 2023, through Our World in Data | Getting Richer | CC BY 4.0. Shown in graphical form, the data must cite all its original papers, which the database's source sheet lists; cite Our World in Data too | Free to use. Cached for 30 days. Checked 29 November 2026 | Bolt and van Zanden (2024), Maddison Project Database 2023, doi:10.1111/joes.12618, and the original papers its source sheet lists, doi:10.34894/INZBF2, with minor processing by Our World in Data (CC BY 4.0) |
| UN World Population Prospects 2024, life expectancy at birth, through Our World in Data | Living Longer | The UN's data is CC BY 3.0 IGO and Our World in Data's processing CC BY 4.0. Cite both. From 1950 every country is UN data; the chart's earlier sources aren't used | Free to use. Cached for 30 days. Checked 29 November 2026 | UN WPP (2024), with major processing by Our World in Data (CC BY 4.0) |
| U.S. Geological Survey earthquake feeds | A Week of Earthquakes | A US Government work, in the public domain; credit the USGS | Free to use. Cached for 10 minutes | U.S. Geological Survey, Earthquake Hazards Program |
| Natural Earth | Country shapes in Getting Richer, coastlines in Magnetic Field Strength | Public domain | Free to use | Natural Earth (public domain) |
| GHSL Urban Centre Database R2024A, European Commission Joint Research Centre | Cities Growing | CC BY 4.0, © European Union. Cite it as the JRC's data catalogue says, with its authors and DOIs | Free to use. Downloaded once and checked against a fixed size and hash | Mari Rivero et al. (2024), GHS-UCDB R2024A – GHS Urban Centre Database 2025, European Commission JRC, doi:10.2905/JRC.05RDPR0, doi:10.2905/1a338be6-7eaf-480c-9664-3a8ade88cbcd (CC BY 4.0) |
| NASA FIRMS, VIIRS 375 m active fires from NOAA-20 and NOAA-21 | A Day of Fires | NASA data, free and open; FIRMS asks to be acknowledged with its name and link, and NASA's LANCE, with its link, and ESDIS | Free to use. The open 24-hour files are cached for an hour | NASA Fire Information for Resource Management System (FIRMS), part of NASA's LANCE and ESDIS, with their links |
| GHS-POP R2023A population grid, European Commission Joint Research Centre | Where 8 Billion People Live | The European Commission's reuse notice, which is CC BY 4.0, © European Union. Cite it as the JRC's data catalogue says, with its authors and DOIs | Free to use. Downloaded once and checked against a fixed size and hash | Schiavina, Freire, Carioli and MacManus (2026), GHS-POP R2023A, its 2025 estimate, European Commission JRC, doi:10.2905/JRC.CXKEDRR, doi:10.2905/2FF68A52-5B5B-4A22-8F40-C41DA8332CFE (CC BY 4.0) |
| World Magnetic Model 2025, NOAA National Centers for Environmental Information and British Geological Survey | Magnetic Field Strength | NOAA states it is in the public domain and may be used freely, and asks to be cited | Free to use. Downloaded once and checked against a fixed size and hash. Checked 27 December 2026 | NOAA NCEI Geomagnetic Modeling Team and British Geological Survey (2024), World Magnetic Model 2025, doi:10.25921/aqfd-sd83 |
| NASA's Solar System Treks: MESSENGER's basemap of Mercury | Mercury | NASA imagery isn't copyrighted; USGS lists no limits on it and asks for its authors to be cited | Free to use. Fetched as tiles and kept. Checked 27 December 2026 | NASA/Johns Hopkins University Applied Physics Laboratory/Carnegie Institution of Washington and USGS Astrogeology, MESSENGER MDIS global basemap, via NASA's Solar System Treks |
| USGS Astrogeology, Magellan's radar map of Venus | Venus | USGS lists it as public domain | Free to use. Downloaded once and checked against a fixed size and hash. Checked 27 December 2026 | NASA/JPL and USGS Astrogeology, Magellan radar C3-MDIR global mosaic |
| NASA's Solar System Treks: the Viking orbiters' map of Mars | Mars | USGS lists it as public domain | Free to use. Fetched as tiles and kept. Checked 27 December 2026 | NASA/JPL, NASA Ames and USGS Astrogeology, Viking colour mosaic MDIM 2.1, via NASA's Solar System Treks |
| NASA Photojournal PIA07782, Cassini's map of Jupiter | Jupiter | NASA imagery isn't copyrighted; credit NASA and its partners | Free to use. Downloaded once and checked against a fixed size and hash. Checked 27 December 2026 | NASA/JPL/Space Science Institute, Cassini's map of Jupiter (PIA07782) |
| Hubble's Outer Planet Atmospheres Legacy (OPAL) maps, STScI's MAST archive | Saturn, Uranus and Neptune | CC BY 4.0. Cite its DOI and say what was changed: each dataset's README does | Free to use. Downloaded once and checked against a fixed size and hash. Checked 27 December 2026 | NASA, ESA, A. Simon (NASA Goddard) and the Outer Planet Atmospheres Legacy (OPAL) program, Hubble Space Telescope, via STScI's MAST, doi:10.17909/T9G593 (CC BY 4.0) |
| Your own GPS files | My Activities | Yours | Free to use. The first and last 400 m of each track are trimmed so your home doesn't show | Whatever you choose |

## What a dataset needs to carry

- **Credits.** sos-forge writes them into the playlist description and the README that travel with every
  dataset. Keep them when you copy the folder to a sphere.
- **A share-alike licence when the data requires it.** A dataset made from data under CC BY-SA, for example, is
  shared under CC BY-SA too. The dataset's README says so.
- **OpenStreetMap's credit.** "© OpenStreetMap contributors" must stay with any image made from it.
