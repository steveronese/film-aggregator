"""Scraper for Paris cinemas via Allociné's showtimes JSON — one source covering every venue in
scrapers/venues/paris.yaml (each entry's `allocine` code).

Allociné's website loads each cinema's programme from

    https://www.allocine.fr/_/showtimes/theater-<code>/d-<YYYY-MM-DD>/[p-<page>/]

which returns one day's films (15 per page) with every showtime, its version (VO / VOSTFR / VF)
and ticketing links. It also gives the French title, the original title and the production year,
which make TMDB matching far more reliable than a bare listing title.

Requests go through the shared polite client (1 request/second per host, backoff on 429), so a
full Paris refresh is ~1,000 requests spread over ~15–20 minutes.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from ..base import BaseScraper
from ..models import Language, RawScreening

log = logging.getLogger(__name__)

API = "https://www.allocine.fr/_/showtimes/theater-{code}/d-{day}/"
THEATER_PAGE = "https://www.allocine.fr/seance/salle_gen_csalle={code}.html"
VENUES_YAML = Path(__file__).resolve().parent.parent / "venues" / "paris.yaml"

# Paris programmes change on Wednesdays and are published about a week ahead, so a week of days
# covers what's actually scheduled.
DAYS_AHEAD = 7
MAX_PAGES = 10  # safety cap; the biggest multiplex needs ~4 pages a day


def language_of(showtime: dict, film_languages: list[str]) -> Language:
    """Read the version from the showtime's localization tags. Allociné's diffusionVersion alone
    misleads: it calls a French film shown in French "DUBBED" (Version.French), so the film's main
    language decides whether a French-version showing is the original (LOCAL) or a dub (VF)."""
    tags = set(showtime.get("tags") or [])
    if "Localization.Subtitle.French" in tags:
        return Language.ORIGINAL_SUBBED  # VOSTFR
    if "Localization.Version.Original" in tags:
        return Language.ORIGINAL
    if "Localization.Version.French" in tags:
        return Language.LOCAL if film_languages[:1] == ["FRENCH"] else Language.DUBBED
    version = (showtime.get("diffusionVersion") or "").upper()
    if version == "ORIGINAL":
        return Language.ORIGINAL
    if version == "LOCAL" or film_languages[:1] == ["FRENCH"]:
        return Language.LOCAL  # untagged, but a French film in Paris is shown in French
    return Language.UNKNOWN


def booking_url(showtime: dict) -> str | None:
    """Prefer the cinema's own ticketing link over Allociné's tracking relay."""
    tickets = (showtime.get("data") or {}).get("ticketing") or []
    urls = [(t.get("provider"), u) for t in tickets for u in (t.get("urls") or [])]
    for provider, url in urls:
        if provider != "relay":
            return url
    return urls[0][1] if urls else None


class AllocineScraper(BaseScraper):
    def __init__(self, cinema_id: str, code: str, **kwargs) -> None:
        self.cinema_id = cinema_id
        self.code = code
        super().__init__(**kwargs)

    def fetch(self) -> list[RawScreening]:
        today = datetime.now(ZoneInfo("Europe/Paris")).date()
        screenings: list[RawScreening] = []
        for offset in range(DAYS_AHEAD):
            screenings.extend(self._fetch_day(today + timedelta(days=offset)))
        return screenings

    def _fetch_day(self, day: date) -> list[RawScreening]:
        out: list[RawScreening] = []
        url = API.format(code=self.code, day=day.isoformat())
        for page in range(1, MAX_PAGES + 1):
            # strict=False: some venues' payloads carry raw control characters in text fields.
            data = json.loads(self.get(url if page == 1 else f"{url}p-{page}/").text, strict=False)
            if data.get("error"):
                # These just mean nothing is scheduled that day.
                if data.get("message") not in ("next.showtime.on", "no.showtime.error"):
                    log.warning("%s: Allociné error for %s: %s", self.cinema_id, day, data.get("message"))
                break
            for result in data.get("results") or []:
                out.extend(self._screenings(result))
            pagination = data.get("pagination") or {}
            if page >= (pagination.get("totalPages") or 1):
                break
        return out

    def _screenings(self, result: dict) -> list[RawScreening]:
        movie = result.get("movie") or {}
        title = (movie.get("title") or "").strip()
        if not title:
            return []
        original = (movie.get("originalTitle") or "").strip() or None
        year = ((movie.get("data") or {}).get("productionYear")) or None
        languages = [str(lang).upper() for lang in movie.get("languages") or []]
        out: list[RawScreening] = []
        for showtimes in (result.get("showtimes") or {}).values():
            for st in showtimes or []:
                try:
                    start = datetime.fromisoformat(st["startsAt"])
                except (KeyError, TypeError, ValueError):
                    continue
                out.append(RawScreening(
                    cinema_id=self.cinema_id,
                    raw_title=title,
                    raw_year=year if isinstance(year, int) else None,
                    raw_original_title=original if original != title else None,
                    start=start,
                    language=language_of(st, languages),
                    booking_url=booking_url(st),
                    source_url=THEATER_PAGE.format(code=self.code),
                ))
        return out


def allocine_scrapers() -> list[AllocineScraper]:
    """One scraper per venue in the Paris registry that has an Allociné code."""
    venues = yaml.safe_load(VENUES_YAML.read_text(encoding="utf-8")) or []
    return [AllocineScraper(v["id"], v["allocine"]) for v in venues if v.get("allocine")]
