"""The cities the site covers. A city is defined by its venue registry (scrapers/venues/<id>.yaml)
plus the TMDB locale its cinemas list titles in, which is what title matching searches with."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class City:
    id: str
    tmdb_language: str  # TMDB `language` for searches: listing titles are in this language
    tmdb_region: str
    tz: str  # listings' local time: "upcoming" is judged on the city's clock


CITIES: dict[str, City] = {
    "milano": City("milano", "it-IT", "IT", "Europe/Rome"),
    "paris": City("paris", "fr-FR", "FR", "Europe/Paris"),
    "london": City("london", "en-GB", "GB", "Europe/London"),
}
