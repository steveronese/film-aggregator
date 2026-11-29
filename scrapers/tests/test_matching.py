"""Tests for the title-matching core. Run with: python -m scrapers.tests.test_matching"""

from __future__ import annotations

from pathlib import Path

from ..ai_matcher import AIMatcher
from ..matching import FilmMatcher, _prefix_score, normalize_title, split_paren_title
from ..tmdb import TMDBClient

FIXTURE_CACHE = Path(__file__).parent / "fixtures" / "tmdb.json"


def test_normalize_strips_noise_and_accents() -> None:
    assert normalize_title("Perfect Days (v.o. sub ita)") == "perfect days"
    assert normalize_title("La Città delle Donne (1980)") == "la citta delle donne"
    assert normalize_title("IL CASO (versione originale sottotitolata)") == "il caso"
    assert normalize_title("Stalker — 1979 restaurato") == "stalker"


def test_listing_formats_and_alt_titles() -> None:
    # UCI premium formats, incl. Webtic's 40-character truncation of them.
    for raw in ("(Sala XL) Avengers: Doomsday Infinity", "Avengers: Doomsday Infinity Vision",
                "4senses- Avengers: Doomsday Infinity V.", "(O.V. - XL) Avengers:Doomsday Infinity"):
        assert normalize_title(raw) == "avengers doomsday", raw
    assert normalize_title("Infinity Pool") == "infinity pool"  # a real title word stays
    assert normalize_title("Shrek - 25th Anniversary") == "shrek"
    assert normalize_title("Dune (Re-Release)") == "dune"
    assert normalize_title("Ken Il Guerriero - Il Film (40° Ann)") == "ken il guerriero il film"
    # A trailing parenthetical title is the original, scored as an alternate; noise is not.
    assert split_paren_title("GIURATO NUMERO 2 (JUROR #2)") == ("GIURATO NUMERO 2", "JUROR #2")
    assert split_paren_title("STORIE PARALLELE (HISTOIRES PARALLÈLES) - V. O.") == \
        ("STORIE PARALLELE - V. O.", "HISTOIRES PARALLÈLES")
    for raw in ("IL CORSETTO (ITA)", "Dune (Re-Release)", "Il ragazzo (1921)", "Spider-Man: (Brand New) Brand New"):
        assert split_paren_title(raw) == (raw, None), raw
    # Truncated listings match the full title only on a long prefix.
    assert _prefix_score("il re dei re la piu grande storia",
                         "il re dei re la piu grande storia mai raccontata") > 0
    assert _prefix_score("dune", "dune parte due") == 0


def test_override_path(matcher: FilmMatcher) -> None:
    film = matcher.match("Perfect Days (v.o. sub ita)")
    assert film is not None and film.tmdb_id == 976893
    assert film.director == "Wim Wenders"


def test_fuzzy_search_path(matcher: FilmMatcher) -> None:
    film = matcher.match("La Chimera")
    assert film is not None and film.tmdb_id == 1042171


def test_unmatched_returns_none(matcher: FilmMatcher) -> None:
    assert matcher.match("Un Film Del Tutto Introvabile 1962") is None


def _run() -> None:
    # Hermetic: forced offline against the committed test fixture, never touches the network
    # or the production cache, regardless of whether TMDB_ACCESS_TOKEN is set.
    matcher = FilmMatcher(
        TMDBClient(cache_path=FIXTURE_CACHE, offline=True),
        ai=AIMatcher(offline=True),
    )
    test_normalize_strips_noise_and_accents()
    test_listing_formats_and_alt_titles()
    test_override_path(matcher)
    test_fuzzy_search_path(matcher)
    test_unmatched_returns_none(matcher)
    print("OK: all matching tests passed")


if __name__ == "__main__":
    _run()
