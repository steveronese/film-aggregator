"""Offline tests for the Milan venue parsers fixed in the coverage audit (Gregorianum, Notorious,
San Fedele, 18tickets). Run with: python -m scrapers.tests.test_milan_sources"""

from __future__ import annotations

import json
import tempfile
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup

from ..cinemas import eighteentickets
from ..cinemas.eighteentickets import AnteoScraper, EighteenTicketsScraper
from ..cinemas.gregorianum import parse_series
from ..cinemas.notorious import NotoriousScraper, nearest_date, split_title
from ..cinemas.sanfedele import parse_when
from ..models import Language


def test_gregorianum_series() -> None:
    html = """<main><p>AMARGA NAVIDAD</p><p>Pedro Almodovar</p><p>Regia:</p>
      <p>ACQUISTA I BIGLIETTI</p><p>1 dicembre 2026</p><p>ore</p><p>22:00</p>
      <p>30 novembre 2026</p><p>ore</p><p>16:30</p><p>Madrid, 2026. Raúl…</p>
      <p>LA VITA E' MERAVIGLIOSA</p><p>Frank Capra</p><p>Regia:</p>
      <p>14 dicembre 2026</p><p>ore</p><p>16:30</p></main>"""
    assert parse_series(html) == [
        ("AMARGA NAVIDAD", datetime(2026, 12, 1, 22, 0)),
        ("AMARGA NAVIDAD", datetime(2026, 11, 30, 16, 30)),
        ("LA VITA E' MERAVIGLIOSA", datetime(2026, 12, 14, 16, 30)),
    ]


def test_notorious() -> None:
    assert split_title("DUNE [2020] - RE-RELEASE") == ("DUNE", 2020, Language.UNKNOWN)
    assert split_title("YOU CAN SEE EVERYTHING | FILM IN INGLESE")[2] == Language.ORIGINAL
    assert split_title("KEN IL GUERRIERO - IL FILM - V.M.14")[0] == "KEN IL GUERRIERO - IL FILM"
    assert split_title("KIKI - CONSEGNE A DOMICILIO | 4K") == ("KIKI - CONSEGNE A DOMICILIO", None, Language.UNKNOWN)
    # Week pages give DD/MM only: a January date seen in late December is next year.
    assert nearest_date(2, 1, date(2026, 12, 30)) == date(2027, 1, 2)
    assert nearest_date(30, 11, date(2026, 11, 29)) == date(2026, 11, 30)

    html = """<div class="filmContainer"><div class="titolo"><span>NEW! </span>BUDDY [2026]</div>
      <ul class="orari"><li><div class="dayName">Lunedì 30/11</div>
      <span class="orario_">17:30</span><span class="orario_">22:20</span></li></ul></div>"""
    scraper = NotoriousScraper("notorious-merlata", "merlata", client=mock.Mock())
    shows = scraper.parse(html, "https://x/merlata/index.php?week=next", date(2026, 11, 29))
    assert [(s.raw_title, s.raw_year, s.start) for s in shows] == [
        ("BUDDY", 2026, datetime(2026, 11, 30, 17, 30)), ("BUDDY", 2026, datetime(2026, 11, 30, 22, 20))]
    assert shows[0].booking_url == "https://x/merlata/index.php"


def test_sanfedele_times() -> None:
    shows = parse_when("Auditorium San Fedele 3 dicembre ore 15.15 e 20.45 (v.o.)", date(2026, 12, 3))
    assert shows == [(datetime(2026, 12, 3, 15, 15), Language.UNKNOWN),
                     (datetime(2026, 12, 3, 20, 45), Language.ORIGINAL_SUBBED)]
    # Year given, single time; the listed date is the fallback only.
    assert parse_when("Auditorium San Fedele 1 dicembre 2026 ore 15.15", date(2026, 12, 1)) == [
        (datetime(2026, 12, 1, 15, 15), Language.UNKNOWN)]


def test_18tickets_titles() -> None:
    card = BeautifulSoup("""<div class="movie"><a class="movie__title">
      V.O. SOTT ITA - BUFFET LIBRE</a><div class="schedule-section-show" id="s"></div></div>""",
                         "html.parser")
    assert EighteenTicketsScraper._card_title(card.select_one("#s")) == "V.O. SOTT ITA - BUFFET LIBRE"

    # A failed title lookup must not be cached: it used to hide the film on every later run.
    with tempfile.TemporaryDirectory() as tmp, \
            mock.patch.object(eighteentickets, "TITLE_CACHE", Path(tmp) / "t.json"):
        scraper = AnteoScraper(client=mock.Mock())
        with mock.patch.object(scraper, "get", side_effect=RuntimeError("429")):
            assert scraper.title_for("1") is None
        scraper._save_titles()
        assert not (Path(tmp) / "t.json").exists() or "anteo.spaziocinema:1" not in json.loads(
            (Path(tmp) / "t.json").read_text())

    # Days after the first come from the date picker, minus the one already rendered.
    page = BeautifulSoup("""<div class="select-date selected" data-target="2026-11-30"></div>
      <div class="select-date" data-target="2026-12-02"></div><div class="select-date"></div>""",
                         "html.parser")
    assert EighteenTicketsScraper._other_dates(page) == ["2026-12-02"]


def _run() -> None:
    test_gregorianum_series()
    test_notorious()
    test_sanfedele_times()
    test_18tickets_titles()
    print("OK: all Milan source tests passed")


if __name__ == "__main__":
    _run()
