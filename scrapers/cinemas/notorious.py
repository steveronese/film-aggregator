"""Scraper for Notorious Cinemas (notoriouscinemas.it), from the chain's own programme pages.

Each venue page (`/<slug>/index.php`) is server-rendered and lists the current programming week
(Thursday–Wednesday); `?week=next` gives the following one once it is published. Every film is a
`.filmContainer` with a `.titolo` and a `ul.orari` of days (`.dayName`, e.g. "Lunedì 30/11") each
holding its `.orario_` times. Years are omitted, so each date is placed nearest to today.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from ..base import BaseScraper
from ..dates import parse_time
from ..models import Language, RawScreening

BASE = "https://www.notoriouscinemas.it"
_DM = re.compile(r"(\d{1,2})/(\d{1,2})")
# Tags after " | " ("FILM IN INGLESE", "4K", "CINEMAMMA") describe the screening, not the film.
_VO_SUBS = re.compile(r"\bv\.?\s*o\.?\s*s|sottotitol|sub\b", re.IGNORECASE)
_VO = re.compile(r"\bv\.?\s*o\.?\b|versione\s+originale|original\s+version|in\s+(?:lingua\s+)?(?:inglese|originale)", re.IGNORECASE)
_RATING = re.compile(r"\s*-?\s*v\.?m\.?\s*1[48]\s*$", re.IGNORECASE)
_YEAR = re.compile(r"\s*\[(\d{4})\]")
_RERELEASE = re.compile(r"\s*-\s*re-?release\s*$", re.IGNORECASE)


def nearest_date(day: int, month: int, today: date) -> date | None:
    """DD/MM with no year → the occurrence closest to today (handles the Dec→Jan rollover)."""
    best = None
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            cand = date(year, month, day)
        except ValueError:
            continue
        if best is None or abs((cand - today).days) < abs((best - today).days):
            best = cand
    return best


def split_title(raw: str) -> tuple[str, int | None, Language]:
    """'DUNE [2020] - RE-RELEASE' / 'X | FILM IN INGLESE' → (clean title, year, language)."""
    raw = re.sub(r"^\s*NEW!\s*", "", raw, flags=re.IGNORECASE)
    title, *tags = [p.strip() for p in raw.split(" | ")]
    tag_text = " ".join(tags)
    if _VO_SUBS.search(tag_text):
        language = Language.ORIGINAL_SUBBED
    elif _VO.search(tag_text):
        language = Language.ORIGINAL
    else:
        language = Language.UNKNOWN
    year_m = _YEAR.search(title)
    title = _RERELEASE.sub("", _RATING.sub("", _YEAR.sub("", title))).strip()
    return title, int(year_m.group(1)) if year_m else None, language


class NotoriousScraper(BaseScraper):
    """One Notorious Cinemas venue, by its URL slug (e.g. 'merlata', 'gloria')."""

    WEEKS = ("", "?week=next")

    def __init__(self, cinema_id: str, slug: str, client=None) -> None:
        self.cinema_id = cinema_id
        self.slug = slug
        super().__init__(client)

    def fetch(self) -> list[RawScreening]:
        today = datetime.now().date()
        screenings: list[RawScreening] = []
        seen: set[tuple[str, datetime]] = set()
        for week in self.WEEKS:
            url = f"{BASE}/{self.slug}/index.php{week}"
            try:
                html = self.get(url).text
            except Exception:  # noqa: BLE001 - next week is often not published yet
                if week:
                    continue
                raise
            for s in self.parse(html, url, today):
                key = (s.raw_title, s.start)
                if key not in seen:
                    seen.add(key)
                    screenings.append(s)
        return screenings

    def parse(self, html: str, url: str, today: date) -> list[RawScreening]:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        out: list[RawScreening] = []
        for film in soup.select(".filmContainer"):
            title_el = film.select_one(".titolo")
            if not title_el:
                continue
            title, year, language = split_title(" ".join(title_el.get_text(" ", strip=True).split()))
            if len(title) < 2:
                continue
            for li in film.select("ul.orari li"):
                day_el = li.select_one(".dayName")
                m = _DM.search(day_el.get_text(" ", strip=True)) if day_el else None
                if not m:
                    continue
                d = nearest_date(int(m.group(1)), int(m.group(2)), today)
                if d is None:
                    continue
                for span in li.select(".orario_"):
                    t = parse_time(span.get_text(strip=True))
                    if t is None:
                        continue
                    out.append(RawScreening(
                        cinema_id=self.cinema_id,
                        raw_title=title,
                        raw_year=year,
                        start=datetime.combine(d, t),
                        language=language,
                        booking_url=url.split("?")[0],
                        source_url=url,
                    ))
        return out


# (cinema_id, notoriouscinemas.it slug) for the Milan venues.
NOTORIOUS_VENUES: list[tuple[str, str]] = [
    ("notorious-merlata", "merlata"),
]


def notorious_scrapers() -> list[NotoriousScraper]:
    return [NotoriousScraper(cid, slug) for cid, slug in NOTORIOUS_VENUES]
