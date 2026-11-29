# Film Aggregator — Milan, Paris & London

A simple, fast, cheap-to-run website that aggregates what films — especially the niche,
hard-to-find, original-language ones — are playing across Milan's, Paris's and London's cinemas. All film
metadata is canonicalized through [TMDB](https://www.themoviedb.org/).

Each city has its own section: `/milano/` (SchermoMilano, Italian + English), `/paris/`
(ÉcranParis, French + English) and `/london/` (ScreenLondon, English), with films, a day-by-day
calendar, venues by type, and a map. Films show TMDB's audience score and link to Letterboxd.

## How it works

```
Python scrapers  →  TMDB matching (cached)  →  data/*.json  →  Astro static site  →  CDN
   (per cinema)       (build time only)         (committed)      (no server/DB)
```

A scheduled job runs the scrapers daily, matches each screening's (often messy, Italian or French)
title to a canonical TMDB film (searching in the city's language), and writes JSON. The Astro site builds static pages from that JSON, so visitors
only ever hit a CDN — no server, no database, no runtime API calls.

## Layout

- `scrapers/` — Python. Venue registries per city in `scrapers/venues/<city>.yaml`; scrapers under
  `scrapers/cinemas/` (one per Milan venue or ticketing backend; `allocine.py` covers all of Paris,
  `clusterflick.py` all of London).
  Run with `python -m scrapers.run`.
- `data/` — build output consumed by the site (`screenings.json`, `films.json`, `cinemas.json`, `unmatched.json`).
- `site/` — Astro static site.

## Development

```bash
# Scrapers
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export TMDB_ACCESS_TOKEN=...   # TMDB v4 read access token (optional offline; required for live matching)
python -m scrapers.run

# Site
cd site && npm install && npm run dev
```

## Attribution

This product uses the TMDB API but is not endorsed or certified by TMDB.

London listings come from [Clusterflick](https://clusterflick.com/)'s open data, © 2025-2026
Clusterflick, MIT licence (`scrapers/venues/CLUSTERFLICK-LICENSE.txt`).

Ratings: Letterboxd has no public API and its terms forbid scraping, so films show TMDB's audience
score (only once 25+ people have voted) and link to the film's Letterboxd page instead.
