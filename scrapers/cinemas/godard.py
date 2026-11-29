"""Scraper for Cinema Godard (Fondazione Prada).

Fondazione Prada's site and ticketing sit behind a WAF that returns 403 to non-browser requests,
so we render the ticketing programme in a headless browser (see scrapers/headless.py). The
programme is a grid of event cards, each reading "Milano | <DD Mon> | <FILM TITLE> | <HH:MM> |
<section>".
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from ..base import BaseScraper
from ..dates import combine, parse_italian_date, parse_time
from ..models import Language, RawScreening

TICKETING_URL = "https://ticketing.fondazioneprada.org/ticketing/UIPublic/CinemaHome.aspx"
SCRAPERAPI_URL = "https://api.scraperapi.com/"

# Godard publishes each month's programme around the 27th–29th and otherwise rarely changes, so the
# cloud run calls ScraperAPI once a week. Monday (0) by Milan date; GODARD_FORCE=1 fetches any day.
FETCH_WEEKDAY = 0

log = logging.getLogger(__name__)


def is_fetch_day(today: date | None = None) -> bool:
    if os.environ.get("GODARD_FORCE"):
        return True
    today = today or datetime.now(ZoneInfo("Europe/Rome")).date()
    return today.weekday() == FETCH_WEEKDAY


class GodardScraper(BaseScraper):
    cinema_id = "godard"
    # Cinema Godard curates international cinema, screened in original language with subtitles.
    default_language = Language.ORIGINAL_SUBBED

    def fetch(self) -> list[RawScreening]:
        # Fondazione Prada's WAF blocks datacenter IPs and no free aggregator carries Godard's
        # showtimes, so we fetch the real ticketing page one of two ways:
        #  - locally (ENABLE_HEADLESS): a real headless browser on a residential IP (free, any day);
        #  - in the cloud (SCRAPERAPI_KEY): via ScraperAPI's residential proxies, once a week.
        # Otherwise we return nothing and run.py preserves Godard's upcoming screenings from the
        # previous run (dropping past ones), so skipped days cost nothing and lose nothing.
        if os.environ.get("ENABLE_HEADLESS"):
            from ..headless import render_html
            return self._parse_html(render_html(TICKETING_URL, wait_ms=4000))
        key = os.environ.get("SCRAPERAPI_KEY")
        if not key:
            log.info("godard: no ENABLE_HEADLESS or SCRAPERAPI_KEY — skipping (preserved from prior run)")
            return []
        if not is_fetch_day():
            log.info("godard: not the weekly ScraperAPI day — skipping (preserved from prior run)")
            return []
        return self._fetch_scraperapi(key)

    def _fetch_scraperapi(self, key: str) -> list[RawScreening]:
        """Cheapest request first: premium proxies alone usually clear the WAF, and JS rendering
        costs ScraperAPI far more credits per call. Only if that returns no programme do we pay for
        a rendered retry. ScraperAPI doesn't bill requests that fail, so a blocked attempt is free."""
        import httpx

        for extra in ({}, {"render": "true"}):
            mode = "premium+render" if extra else "premium"
            try:
                r = httpx.get(SCRAPERAPI_URL, timeout=120, params={
                    "api_key": key, "url": TICKETING_URL, "premium": "true",
                    "country_code": "it", **extra})
                r.raise_for_status()
            except httpx.HTTPError as e:
                # Never log `e` as-is: httpx errors include the URL, which carries the api_key.
                status = getattr(getattr(e, "response", None), "status_code", None)
                log.warning("godard: ScraperAPI %s fetch failed (%s, status %s)",
                            mode, type(e).__name__, status)
                continue
            screenings = self._parse_html(r.text)
            if screenings:
                log.info("godard: %d screenings via ScraperAPI %s", len(screenings), mode)
                return screenings
            log.warning("godard: ScraperAPI %s returned no programme", mode)
        return []

    def _parse_html(self, html: str) -> list[RawScreening]:
        return self._parse(BeautifulSoup(html, "html.parser"))

    def _parse(self, soup: BeautifulSoup) -> list[RawScreening]:
        screenings: list[RawScreening] = []
        seen: set[tuple[str, str]] = set()

        for card in soup.select(".col-xs-6.col-sm-4.col-md-3"):
            # Card layout: location · date(.block-title) · TITLE(.related-event-date[0]) · time · section
            rel = card.select(".related-event-date")
            title = rel[0].get_text(" ", strip=True) if rel else None
            text = " ".join(card.stripped_strings)
            day = parse_italian_date(text)
            start_time = parse_time(text)
            if not title or day is None or start_time is None:
                continue
            start = combine(day, start_time)
            key = (title, start.isoformat())
            if key in seen:
                continue
            seen.add(key)
            screenings.append(
                RawScreening(
                    cinema_id=self.cinema_id,
                    raw_title=title,
                    start=start,
                    language=self.default_language,
                    source_url=TICKETING_URL,
                )
            )
        return screenings
