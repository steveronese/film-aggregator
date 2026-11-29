"""Scraper for San Fedele Cinema (Auditorium San Fedele), from the foundation's own listings.

The venue sells through Webtic, but Webtic's scheduling API answers with an error for it, so we
read sanfedele.net instead. The "in cartellone" carousel has one slide per film with
`data-date="DD/MM/YYYY"`; the film's page (centrosanfedele.net/cinema/<slug>/) carries the times
in its `.wwh` line, e.g. "Auditorium San Fedele 3 dicembre ore 15.15 e 20.45 (v.o.)", where a
"(v.o.)" tag marks the showing it follows as original version.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from ..base import BaseScraper
from ..dates import parse_dmy, parse_italian_date, parse_time
from ..models import Language, RawScreening

LISTING = "https://www.sanfedele.net/progetti/san-fedele-cinema/"
_TIME_TAG = re.compile(r"(\d{1,2}[.:]\d{2})\s*(\(\s*v\.?\s*o\.?[^)]*\))?", re.IGNORECASE)
_PART = re.compile(r"\s*\(\s*parte\s+\d+\s*\)\s*$", re.IGNORECASE)


def parse_when(text: str, fallback: date) -> list[tuple[datetime, Language]]:
    """'Auditorium San Fedele 3 dicembre ore 15.15 e 20.45 (v.o.)' → dated showings."""
    text = " ".join(text.split())
    d = parse_italian_date(text, today=fallback - timedelta(days=1)) or fallback
    times_part = text.split(" ore ", 1)[1] if " ore " in text else text
    out = []
    for m in _TIME_TAG.finditer(times_part):
        t = parse_time(m.group(1))
        if t is not None:
            out.append((datetime.combine(d, t), Language.ORIGINAL_SUBBED if m.group(2) else Language.UNKNOWN))
    return out


class SanFedeleScraper(BaseScraper):
    cinema_id = "san-fedele"

    def fetch(self) -> list[RawScreening]:
        from bs4 import BeautifulSoup

        today = datetime.now().date()
        soup = BeautifulSoup(self.get(LISTING).text, "html.parser")
        films: dict[str, tuple[str, date]] = {}  # url → (title, listed date)
        for slide in soup.select(".swiper-slide[data-date]"):
            day = parse_dmy(slide.get("data-date") or "")
            a = slide.select_one('a[href*="/cinema/"]')
            title_el = slide.select_one(".title")
            if not (day and a and title_el) or day < today:
                continue
            films.setdefault(a["href"], (title_el.get_text(" ", strip=True), day))

        screenings: list[RawScreening] = []
        for url, (title, day) in films.items():
            page = BeautifulSoup(self.get(url).text, "html.parser")
            when = page.select_one(".wwh")
            shows = parse_when(when.get_text(" ", strip=True), day) if when else []
            buy = page.select_one('a[href*="webtic.it"]')
            for start, language in shows:
                screenings.append(RawScreening(
                    cinema_id=self.cinema_id,
                    raw_title=_PART.sub("", title),
                    start=start,
                    language=language,
                    booking_url=buy["href"] if buy else url,
                    source_url=url,
                ))
        return screenings
