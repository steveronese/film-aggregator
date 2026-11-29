"""Scraper for Sala Gregorianum (gregorianum.com), from the venue's own season pages.

Gregorianum is a parish hall that screens two seasonal series, each with its own page listing
every film of the cycle with dated showings:

  - "Al cinema sotto casa": one film a week, Monday afternoon + Tuesday evening;
  - "Un cinema per amico": children's films, every other Sunday afternoon.

The pages are Wix, server-rendered. Each film reads, in text order: TITLE, director, "Regia:",
then "<d> <month> <yyyy>" / "ore" / "HH:MM" for each showing. (mymovies, used before, only knows
the current day, so the site showed one film at most.)
"""

from __future__ import annotations

import logging
import re
from datetime import datetime

from ..base import BaseScraper
from ..dates import IT_MONTHS, parse_time
from ..models import Language, RawScreening

log = logging.getLogger(__name__)

BASE = "https://www.gregorianum.com"
SERIES_PAGES = ("al-cinema-sotto-casa", "un-cinema-per-amico")
_DATE = re.compile(r"^(\d{1,2})\s+([a-zà]+)\s+(\d{4})$", re.IGNORECASE)
_TIME = re.compile(r"^\d{1,2}[:.]\d{2}$")


def parse_series(html: str) -> list[tuple[str, datetime]]:
    """(title, start) for every dated showing on one series page."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    root = soup.find("main") or soup
    lines = [" ".join(l.split()) for l in root.get_text("\n").split("\n")]
    lines = [l for l in lines if l]

    out: list[tuple[str, datetime]] = []
    title: str | None = None
    for i, line in enumerate(lines):
        if line.rstrip(":").lower() == "regia":
            title = lines[i - 2] if i >= 2 else None
            continue
        m = _DATE.match(line)
        if not (m and title):
            continue
        month = IT_MONTHS.get(m.group(2).lower())
        # The time follows within a couple of lines ("ore", "16:30").
        t = next((parse_time(x) for x in lines[i + 1:i + 4] if _TIME.match(x)), None)
        if not month or t is None:
            continue
        try:
            start = datetime(int(m.group(3)), month, int(m.group(1)), t.hour, t.minute)
        except ValueError:
            continue
        out.append((title, start))
    return out


class GregorianumScraper(BaseScraper):
    cinema_id = "gregorianum"

    def fetch(self) -> list[RawScreening]:
        now = datetime.now()
        screenings: list[RawScreening] = []
        for page in SERIES_PAGES:
            url = f"{BASE}/{page}"
            found = parse_series(self.get(url).text)
            if not found:
                log.warning("gregorianum: no dated films on %s — page layout changed?", url)
            for title, start in found:
                if start < now.replace(hour=0, minute=0, second=0, microsecond=0):
                    continue
                screenings.append(RawScreening(
                    cinema_id=self.cinema_id,
                    raw_title=title,
                    start=start,
                    language=Language.UNKNOWN,
                    booking_url=url,
                    source_url=url,
                ))
        return screenings
