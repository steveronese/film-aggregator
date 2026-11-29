"""Registry of active cinema scrapers, for every city.

Add a cinema by implementing a BaseScraper subclass in its own module here and appending its
class to SCRAPERS. The orchestrator (scrapers.run) instantiates and runs each one.
"""

from __future__ import annotations

from ..base import BaseScraper
from .allocine import allocine_scrapers
from .bandhi import BeltradeScraper
from .cineteca import CinetecaScraper
from .clusterflick import ClusterflickScraper
from .godard import GodardScraper
from .gregorianum import GregorianumScraper
from .manual import ManualScraper
from .mymovies import mymovies_scrapers
from .notorious import notorious_scrapers
from .sanfedele import SanFedeleScraper
from .webtic import webtic_scrapers
from .eighteentickets import (
    AnteoScraper,
    AriAnteoFabbricaDelVaporeScraper,
    AriAnteoIncoronataScraper,
    AriAnteoPalazzoRealeScraper,
    AriAnteoVillaRealeScraper,
    AriostoScraper,
    CityLifeAnteoScraper,
    IlCineminoScraper,
)

SCRAPERS: list[type[BaseScraper]] = [
    # ---- Milano ----
    BeltradeScraper,
    CinetecaScraper,
    AnteoScraper,
    AriostoScraper,
    CityLifeAnteoScraper,
    IlCineminoScraper,
    GodardScraper,  # headless (Playwright) — Fondazione Prada
    ManualScraper,  # manual entries from manual_screenings.yaml (Cinema Godard, museums, ...)
    # Seasonal open-air (empty off-season):
    AriAnteoIncoronataScraper,
    AriAnteoPalazzoRealeScraper,
    AriAnteoVillaRealeScraper,
    AriAnteoFabbricaDelVaporeScraper,
    # Webtic venues (Arcobaleno, Ducale, Plinius, Orfeo, Colosseo, Eliseo, Centrale,
    # Notorious Gloria, UCI Bicocca, Cinelandia Certosa) — pre-configured instances:
    *webtic_scrapers(),
    SanFedeleScraper,  # its own listings (Webtic's API errors for this venue)
    GregorianumScraper,  # its two season pages (weekly series, dated through the cycle)
    *notorious_scrapers(),  # Notorious Merlata Bloom, from the chain's own two-week programme
    # mymovies fallback (today-only) for Cinema Mexico, whose own site is down:
    *mymovies_scrapers(),
    # ---- Paris ----
    # Every venue in scrapers/venues/paris.yaml, via Allociné's showtimes (one scraper per venue):
    *allocine_scrapers(),
    # ---- London ----
    # Every venue in scrapers/venues/london.yaml, from Clusterflick's daily open data (one download):
    ClusterflickScraper,
]
