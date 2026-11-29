"""Orchestrator: scrape every registered cinema in every city, match titles to TMDB, write data/*.json.

Run with:  python -m scrapers.run
"""

from __future__ import annotations

import json
import logging
from collections import Counter, OrderedDict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from .cinemas import SCRAPERS
from .cities import CITIES
from .matching import HIGH_CONFIDENCE, FilmMatcher
from .models import Cinema, Film, Language, RawScreening, ReviewEntry, Screening, UnmatchedTitle
from .tmdb import TMDBClient

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
# httpx logs every request URL at INFO. That's hundreds of noise lines per run, and some URLs carry
# credentials in the query string (ScraperAPI's api_key) — keep them out of CI and /tmp logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("scrapers.run")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
VENUES_DIR = Path(__file__).parent / "venues"


def load_cinemas() -> list[Cinema]:
    """Every city's venue registry: scrapers/venues/<city>.yaml, the city taken from the file name."""
    cinemas: list[Cinema] = []
    for city in CITIES:
        raw = yaml.safe_load((VENUES_DIR / f"{city}.yaml").read_text(encoding="utf-8")) or []
        cinemas.extend(Cinema(**c, city=city) for c in raw)
    dupes = [cid for cid, n in Counter(c.id for c in cinemas).items() if n > 1]
    if dupes:  # ids key screenings and URLs, so they must be unique across cities too
        raise ValueError(f"Duplicate cinema ids across venue registries: {dupes}")
    return cinemas


def collect_raw() -> list[RawScreening]:
    raw: list[RawScreening] = []
    for scraper in SCRAPERS:
        # SCRAPERS holds both classes (instantiated here) and pre-configured instances.
        instance = scraper() if isinstance(scraper, type) else scraper
        raw.extend(instance.fetch_safe())
    return raw


def is_upcoming(s: RawScreening, now: datetime) -> bool:
    return s.start >= now


def city_now(city: str) -> datetime:
    """The city's wall-clock time, naive like the listings' start times."""
    return datetime.now(ZoneInfo(CITIES[city].tz)).replace(tzinfo=None)


def resolve_language(language: Language, film: Film | None, city: str) -> Language:
    """English-language cities list no version: an untagged screening of a foreign-language film is
    shown in its original language with English subtitles (what the site's "OV" filter means
    there), and an English-language film is just local."""
    if city != "london" or language != Language.UNKNOWN or film is None or not film.original_language:
        return language
    return Language.LOCAL if film.original_language == "en" else Language.ORIGINAL_SUBBED


def build(raw_screenings: list[RawScreening], matcher: FilmMatcher, city_of: dict[str, str]):
    """Resolve raw screenings to TMDB films, searching in each venue's city language.
    Returns (screenings, films, unmatched, review)."""
    films: dict[int, Film] = {}
    unmatched: "OrderedDict[tuple[str, int | None, str], UnmatchedTitle]" = OrderedDict()
    review: dict[tuple[str, int], ReviewEntry] = {}
    screenings: list[Screening] = []

    for rs in raw_screenings:
        city = city_of.get(rs.cinema_id, "milano")
        result = matcher.film_by_id(rs.tmdb_id) if rs.tmdb_id else matcher.match_detailed(
            rs.raw_title, rs.raw_year, city, rs.raw_original_title)
        if rs.tmdb_id and result.film is None:  # stale id at the source: fall back to matching
            result = matcher.match_detailed(rs.raw_title, rs.raw_year, city, rs.raw_original_title)
        film = result.film
        tmdb_id = None
        if film is not None:
            tmdb_id = film.tmdb_id
            films[film.tmdb_id] = film
            # Flag AI-picked or borderline-confidence matches for a human glance.
            if result.method == "ai" or (result.confidence is not None and result.confidence < HIGH_CONFIDENCE + 5):
                review[(rs.raw_title, film.tmdb_id)] = ReviewEntry(
                    raw_title=rs.raw_title, tmdb_id=film.tmdb_id, matched_title=film.title,
                    method=result.method, confidence=result.confidence,
                )
        else:
            key = (rs.raw_title, rs.raw_year, rs.cinema_id)
            if key in unmatched:
                unmatched[key].occurrences += 1
            else:
                unmatched[key] = UnmatchedTitle(
                    raw_title=rs.raw_title, raw_year=rs.raw_year, cinema_id=rs.cinema_id
                )
        screenings.append(
            Screening(
                cinema_id=rs.cinema_id,
                tmdb_id=tmdb_id,
                raw_title=rs.raw_title,
                start=rs.start,
                hall=rs.hall,
                language=resolve_language(rs.language, film, city),
                booking_url=rs.booking_url,
                source_url=rs.source_url,
            )
        )

    return screenings, list(films.values()), list(unmatched.values()), list(review.values())


def preserve_last_known(screenings: list[Screening], films: list[Film], nows: dict[str, datetime],
                        city_of: dict[str, str]) -> None:
    """For any venue that returned NO screenings this run (a transient failure, or a venue that
    can only be scraped from a residential IP like Godard), carry over its still-upcoming
    screenings from the previously committed data instead of dropping the venue entirely.
    Mutates `screenings` and `films` in place."""
    prev_path = DATA_DIR / "screenings.json"
    if not prev_path.exists():
        return
    prev_screenings = json.loads(prev_path.read_text(encoding="utf-8"))
    prev_films = {f["tmdb_id"]: f for f in json.loads((DATA_DIR / "films.json").read_text("utf-8"))}

    fresh_cinemas = {s.cinema_id for s in screenings}
    film_ids = {f.tmdb_id for f in films}
    carried = 0
    for ps in prev_screenings:
        if ps["cinema_id"] in fresh_cinemas:
            continue  # venue scraped successfully this run
        if ps["cinema_id"] not in city_of:
            continue  # venue since removed from its registry
        if datetime.fromisoformat(ps["start"]) < nows[city_of[ps["cinema_id"]]]:
            continue  # drop past showings
        screenings.append(Screening(**ps))
        carried += 1
        tid = ps.get("tmdb_id")
        if tid and tid not in film_ids and tid in prev_films:
            films.append(Film(**prev_films[tid]))
            film_ids.add(tid)
    if carried:
        stale = {s.cinema_id for s in screenings if s.cinema_id not in fresh_cinemas}
        log.info("Preserved %d upcoming screenings for non-scraped venues: %s", carried, ", ".join(sorted(stale)))


def write_json(path: Path, models) -> None:
    path.write_text(
        json.dumps([m.model_dump(mode="json") for m in models], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    # Screening times are naive city-local datetimes; compare each against its own city's clock,
    # not the host's (the GitHub Actions runner is UTC, which kept shows that had started earlier).
    cinemas = load_cinemas()
    city_of = {c.id: c.city for c in cinemas}
    nows = {city: city_now(city) for city in CITIES}

    raw = []
    for s in collect_raw():
        if s.cinema_id not in city_of:
            log.warning("Screening references unknown cinema_id %r", s.cinema_id)
            continue
        if is_upcoming(s, nows[city_of[s.cinema_id]]):
            raw.append(s)

    tmdb = TMDBClient()
    matcher = FilmMatcher(tmdb)
    screenings, films, unmatched, review = build(raw, matcher, city_of)
    tmdb.save_cache()
    matcher.ai.save()

    preserve_last_known(screenings, films, nows, city_of)

    screenings.sort(key=lambda s: (s.start, s.cinema_id))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_json(DATA_DIR / "cinemas.json", cinemas)
    write_json(DATA_DIR / "screenings.json", screenings)
    write_json(DATA_DIR / "films.json", films)
    write_json(DATA_DIR / "unmatched.json", unmatched)
    write_json(DATA_DIR / "review.json", review)

    matched = sum(1 for s in screenings if s.tmdb_id is not None)
    log.info(
        "Wrote %d screenings (%d matched, %d unmatched titles, %d to review), %d films, %d cinemas.",
        len(screenings), matched, len(unmatched), len(review), len(films), len(cinemas),
    )
    for city in CITIES:
        mine = [s for s in screenings if city_of.get(s.cinema_id) == city]
        log.info("  %s: %d screenings (%d matched) at %d venues", city, len(mine),
                 sum(1 for s in mine if s.tmdb_id is not None), len({s.cinema_id for s in mine}))
    if review:
        log.info("AI/borderline matches to review: %s",
                 ", ".join(f"{r.raw_title!r}→{r.matched_title!r}({r.method})" for r in review[:10]))
    if unmatched:
        log.info("Unmatched (triage into overrides.yaml): %s",
                 ", ".join(f"{u.raw_title!r}" for u in unmatched))


if __name__ == "__main__":
    main()
