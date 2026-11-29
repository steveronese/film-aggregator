"""Tests for the multi-city pieces: Allociné version parsing, French listing noise, per-city TMDB
cache keys and the venue registries. Run with: python -m scrapers.tests.test_cities"""

from __future__ import annotations

import tempfile
from pathlib import Path

from datetime import datetime, timezone

from ..cinemas.allocine import AllocineScraper, booking_url, language_of
from ..cinemas.clusterflick import screenings_from
from ..matching import normalize_title
from ..models import Film, Language
from ..run import load_cinemas, resolve_language
from ..tmdb import TMDBClient


def _st(*tags: str, version: str | None = None) -> dict:
    return {"tags": list(tags), "diffusionVersion": version}


def test_allocine_versions() -> None:
    # VOSTFR: an English film with French subtitles.
    assert language_of(_st("Localization.Subtitle.French", "Localization.Version.Original"), ["ENGLISH"]) \
        == Language.ORIGINAL_SUBBED
    # Allociné marks a French film shown in French as DUBBED/Version.French — it's the original.
    assert language_of(_st("Localization.Version.French", version="DUBBED"), ["FRENCH"]) == Language.LOCAL
    # ...but a foreign film in a French version is a real dub (VF).
    assert language_of(_st("Localization.Version.French", version="DUBBED"), ["ENGLISH", "FRENCH"]) == Language.DUBBED
    assert language_of(_st("Localization.Version.Original"), ["ITALIAN"]) == Language.ORIGINAL
    # Untagged: a French film is LOCAL; anything else is honestly unknown.
    assert language_of(_st(), ["FRENCH"]) == Language.LOCAL
    assert language_of(_st(), ["ENGLISH"]) == Language.UNKNOWN
    assert not Language.LOCAL.is_original and Language.ORIGINAL_SUBBED.is_original


def test_allocine_screening_fields() -> None:
    result = {
        "movie": {"title": "Le Sabre des gardiens", "originalTitle": "Shou Hu Zhe", "languages": ["MANDARIN"],
                  "data": {"productionYear": 2026}},
        "showtimes": {"original": [{
            "startsAt": "2026-12-01T20:15:00",
            "tags": ["Localization.Subtitle.French", "Localization.Version.Original"],
            "data": {"ticketing": [
                {"provider": "relay", "urls": ["https://relay.example/x"]},
                {"provider": "default", "urls": ["https://cinema.example/book/1"]},
            ]},
        }]},
    }
    [s] = AllocineScraper("test-venue", "C0000")._screenings(result)
    assert (s.raw_title, s.raw_original_title, s.raw_year) == ("Le Sabre des gardiens", "Shou Hu Zhe", 2026)
    assert s.language == Language.ORIGINAL_SUBBED and s.start.hour == 20
    assert s.booking_url == "https://cinema.example/book/1"  # the cinema's own link beats the relay
    assert booking_url({"data": {"ticketing": [{"provider": "relay", "urls": ["https://r/1"]}]}}) == "https://r/1"


def test_french_listing_noise() -> None:
    assert normalize_title("Paper Tiger (VOSTFR)") == "paper tiger"
    assert normalize_title("Les Enfants du paradis - Version restaurée") == "les enfants du paradis"
    assert normalize_title("Congo Boy + rencontre avec l'équipe") == "congo boy"
    assert normalize_title("Liverpool avant-première") == "liverpool"
    assert normalize_title("1984") == "1984"  # a title that is only a year survives


def test_tmdb_cache_keys_per_language() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "tmdb.json"
        cache.write_text('{"search": {"amour|": [{"id": 1}], "amour||fr-FR": [{"id": 2}]}, "movie": {}}')
        tmdb = TMDBClient(cache_path=cache, offline=True)
        # Italian keeps the original key format (existing cache stays valid); French is separate.
        assert tmdb.search_movie("amour")[0]["id"] == 1
        assert tmdb.search_movie("amour", language="fr-FR", region="FR")[0]["id"] == 2


def test_venue_registries() -> None:
    cinemas = load_cinemas()  # raises on ids duplicated across cities
    cities = {c.city for c in cinemas}
    assert cities == {"milano", "paris", "london"}, cities
    for city, minimum in (("paris", 80), ("london", 150)):
        venues = [c for c in cinemas if c.city == city]
        assert len(venues) > minimum, city
        assert all(c.lat is not None and c.lng is not None for c in venues), f"every {city} venue is mapped"
    assert all(c.category in {"arthouse", "museum", "openair", "community", "multiplex"} for c in cinemas)


def _cf_data() -> dict:
    """A two-movie Clusterflick export: one matched to TMDB, one double bill."""
    ms = lambda iso: int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp() * 1000)
    return {"movies": {
        "496243": {"id": "496243", "title": "Parasite", "year": "2019", "showings": {
            "s1": {"venueId": "princecharlescinema.com", "url": "https://pcc/parasite"},
            "s2": {"venueId": "somewhere.new", "url": "https://new"}},
            "performances": [
                {"showingId": "s1", "time": ms("2026-07-01T19:30"), "screen": "Downstairs", "bookingUrl": "https://pcc/book"},
                {"showingId": "s1", "time": ms("2026-07-20T19:30")},  # beyond the week
                {"showingId": "s2", "time": ms("2026-07-01T20:00")}]},
        "ab12cd": {"id": "ab12cd", "title": "Double Bill", "includedMovies": ["1", "2"], "showings": {
            "s3": {"venueId": "princecharlescinema.com"}},
            "performances": [{"showingId": "s3", "time": ms("2026-07-02T18:00")}]},
    }}


def test_clusterflick() -> None:
    venues = {"princecharlescinema.com": "prince-charles-cinema"}
    shows, unknown = screenings_from(_cf_data(), venues, datetime(2026, 7, 1, 12, 0))
    assert [(s.raw_title, s.tmdb_id, s.start, s.hall) for s in shows] == [
        # UTC 19:30 in July is 20:30 London time (BST).
        ("Parasite", 496243, datetime(2026, 7, 1, 20, 30), "Downstairs"),
        ("Double Bill", None, datetime(2026, 7, 2, 19, 0), None),
    ]
    assert shows[0].booking_url == "https://pcc/book" and shows[0].raw_year == 2019
    assert unknown == {"somewhere.new": 1}


def test_london_versions() -> None:
    korean = Film(tmdb_id=1, title="x", original_language="ko")
    english = Film(tmdb_id=2, title="y", original_language="en")
    assert resolve_language(Language.UNKNOWN, korean, "london") == Language.ORIGINAL_SUBBED
    assert resolve_language(Language.UNKNOWN, english, "london") == Language.LOCAL
    assert resolve_language(Language.UNKNOWN, korean, "milano") == Language.UNKNOWN  # Milan dubs
    assert resolve_language(Language.UNKNOWN, None, "london") == Language.UNKNOWN


def _run() -> None:
    test_allocine_versions()
    test_allocine_screening_fields()
    test_french_listing_noise()
    test_tmdb_cache_keys_per_language()
    test_venue_registries()
    test_clusterflick()
    test_london_versions()
    print("OK: all city tests passed")


if __name__ == "__main__":
    _run()
