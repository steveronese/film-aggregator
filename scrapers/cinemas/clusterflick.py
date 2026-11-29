"""London listings, from Clusterflick's open data (https://clusterflick.com, MIT licence).

Clusterflick scrapes ~500 London venues (the chains, independents, BFI, film clubs, pop-ups) and
publishes the result daily as a GitHub release asset, `combined-data.json`: venues, and movies with
their showings (venue, URL) and performances (time, screen, booking link). Most movies are already
resolved to TMDB (`id` is the TMDB id), so those screenings skip our title matching.

One download (~18 MB) covers the whole city, so London costs a single request a day. Only venues in
scrapers/venues/london.yaml (key `clusterflick`) are kept: run scripts/build_london_venues.py to add
venues that are new in the data.

Copyright (c) 2025-2026 Clusterflick — MIT licence, see scrapers/venues/CLUSTERFLICK-LICENSE.txt.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from ..base import BaseScraper
from ..models import Language, RawScreening

log = logging.getLogger(__name__)

SOURCE = "https://github.com/clusterflick/data-combined/releases/latest/download/combined-data.json"
REGISTRY = Path(__file__).parent.parent / "venues" / "london.yaml"
LONDON = ZoneInfo("Europe/London")
# A week, like Paris: London publishes Friday–Thursday weeks, and a week of ~2,400 showings a day is
# already the largest city on the site.
DAYS_AHEAD = 7


def download(client) -> dict:
    """The latest combined-data.json (follows GitHub's redirect to the release asset)."""
    from ..http import get

    return json.loads(get(client, SOURCE, timeout=120).text)


def tmdb_id_of(movie: dict) -> int | None:
    """Clusterflick's movie id is the TMDB id once matched; unmatched ones and double bills
    (`includedMovies`) carry a hash instead."""
    mid = str(movie.get("id") or "")
    if movie.get("isUnmatched") or movie.get("includedMovies") or not mid.isdigit():
        return None
    return int(mid)


def screenings_from(data: dict, venue_ids: dict[str, str], now: datetime,
                    days_ahead: int = DAYS_AHEAD) -> tuple[list[RawScreening], Counter]:
    """RawScreenings within [now, now + days_ahead) at registry venues; also counts performances at
    venues the registry doesn't have yet (by Clusterflick venue id). `now` is naive London time."""
    until = now + timedelta(days=days_ahead)
    out: list[RawScreening] = []
    unknown: Counter = Counter()
    movies = data.get("movies") or {}
    for movie in (movies.values() if isinstance(movies, dict) else movies):
        title = (movie.get("title") or "").strip()
        if not title:
            continue
        tmdb_id = tmdb_id_of(movie)
        showings = movie.get("showings") or {}
        for perf in movie.get("performances") or []:
            showing = showings.get(perf.get("showingId")) or {}
            venue = showing.get("venueId")
            ms = perf.get("time")
            if not venue or not isinstance(ms, (int, float)):
                continue
            start = datetime.fromtimestamp(ms / 1000, timezone.utc).astimezone(LONDON).replace(tzinfo=None)
            if not (now <= start < until):
                continue
            cinema_id = venue_ids.get(venue)
            if cinema_id is None:
                unknown[venue] += 1
                continue
            out.append(RawScreening(
                cinema_id=cinema_id,
                raw_title=title,
                raw_year=int(movie["year"]) if str(movie.get("year") or "").isdigit() else None,
                tmdb_id=tmdb_id,
                start=start,
                hall=(perf.get("screen") or None),
                language=Language.UNKNOWN,  # resolved from the film's original language in run.py
                booking_url=perf.get("bookingUrl") or showing.get("url"),
                source_url=showing.get("url") or perf.get("bookingUrl"),
            ))
    return out, unknown


class ClusterflickScraper(BaseScraper):
    """Every London venue at once. `cinema_id` only labels the log line."""

    cinema_id = "london"

    def fetch(self) -> list[RawScreening]:
        registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8")) or []
        venue_ids = {v["clusterflick"]: v["id"] for v in registry if v.get("clusterflick")}
        now = datetime.now(LONDON).replace(tzinfo=None)
        screenings, unknown = screenings_from(download(self._client), venue_ids, now)
        if unknown:
            log.info("london: %d showings at %d venues not in london.yaml (run "
                     "scripts/build_london_venues.py to add them): %s", sum(unknown.values()),
                     len(unknown), ", ".join(v for v, _ in unknown.most_common(8)))
        return screenings
