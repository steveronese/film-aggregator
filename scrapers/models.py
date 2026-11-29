"""Data models — the contract between the Python pipeline and the Astro site.

The scrapers emit `RawScreening`s. The orchestrator resolves each one to a canonical TMDB
`Film` and emits `Screening`s plus a deduplicated list of `Film`s. Everything written to
`data/*.json` validates against these models.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class Language(str, Enum):
    """How the film is presented at this screening."""

    ORIGINAL = "original"          # original audio, no subtitles
    ORIGINAL_SUBBED = "original_subbed"  # original audio + local subtitles (VO sub-ita / VOSTFR)
    DUBBED = "dubbed"              # dubbed into the local language (ITA / VF)
    # A film in the city's own language, shown as made (a French film in Paris). Not "VO": local
    # listings reserve that for foreign films shown undubbed, and so does the site's VO filter.
    LOCAL = "local"
    UNKNOWN = "unknown"

    @property
    def is_original(self) -> bool:
        return self in (Language.ORIGINAL, Language.ORIGINAL_SUBBED)


class Cinema(BaseModel):
    """A venue. Loaded from scrapers/venues/<city>.yaml; written to data/cinemas.json for the site.
    Scraper-only keys in the YAML (e.g. `allocine`) are ignored here and never reach the site."""

    id: str
    city: str                      # registry file stem: "milano" | "paris" (see scrapers/cities.py)
    name: str
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    website: str | None = None
    neighborhood: str | None = None
    # arthouse / museum / openair / multiplex — used for map markers & grouping.
    category: str | None = None


class RawScreening(BaseModel):
    """One screening as emitted by a scraper, before TMDB matching."""

    cinema_id: str
    raw_title: str
    raw_year: int | None = None
    # The film's original-language title when the source provides it (Allociné does). Matching
    # scores TMDB candidates against it too, which disambiguates same-titled films.
    raw_original_title: str | None = None
    # The TMDB id when the source has already resolved the film (Clusterflick does): skips matching.
    tmdb_id: int | None = None
    start: datetime
    hall: str | None = None
    language: Language = Language.UNKNOWN
    booking_url: str | None = None
    source_url: str | None = None


class Film(BaseModel):
    """A canonical film, sourced entirely from TMDB."""

    tmdb_id: int
    title: str                     # Italian title (search done with language=it-IT)
    original_title: str | None = None
    italian_title: str | None = None
    year: int | None = None
    poster_path: str | None = None  # TMDB image path, e.g. "/abc.jpg" (Italian poster)
    poster_path_fr: str | None = None  # French poster, for the Paris pages
    poster_path_en: str | None = None  # English poster, shown when a visitor switches to English
    overview: str | None = None
    title_en: str | None = None      # English title + overview, for the EN version of the site
    overview_en: str | None = None
    title_fr: str | None = None      # French title + overview, for the Paris pages
    overview_fr: str | None = None
    runtime: int | None = None
    director: str | None = None
    genres: list[str] = Field(default_factory=list)   # Italian names (TMDB it-IT)
    # TMDB's audience score (0-10) and how many votes it rests on; the site shows it only when the
    # count makes it meaningful.
    original_language: str | None = None  # ISO 639-1, e.g. "en", "ko"
    rating: float | None = None
    rating_count: int | None = None
    genre_ids: list[int] = Field(default_factory=list)  # TMDB genre ids: the site labels them per language


class Screening(BaseModel):
    """A RawScreening resolved against TMDB. `tmdb_id` is None when matching failed."""

    cinema_id: str
    tmdb_id: int | None = None
    raw_title: str
    start: datetime
    hall: str | None = None
    language: Language = Language.UNKNOWN
    booking_url: str | None = None
    source_url: str | None = None


class UnmatchedTitle(BaseModel):
    """A title we could not confidently match — triage these into overrides.yaml."""

    raw_title: str
    raw_year: int | None = None
    cinema_id: str
    occurrences: int = 1


class ReviewEntry(BaseModel):
    """A match worth a human glance — AI-picked or borderline-confidence. Catches false positives."""

    raw_title: str
    tmdb_id: int
    matched_title: str
    method: str  # 'fuzzy' | 'ai'
    confidence: float | None = None
