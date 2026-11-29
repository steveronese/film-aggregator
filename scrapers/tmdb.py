"""Thin TMDB API client with an on-disk cache.

Caching is essential to "cheap to run": we only ever call TMDB during the scheduled scrape, and
repeated titles (a film runs for weeks across many cinemas) hit the cache. The cache is committed
so builds are reproducible and work offline.

Auth: set TMDB_ACCESS_TOKEN (v4 read token, preferred) or TMDB_API_KEY (v3). With neither, the
client runs in cache-only mode — useful for offline development and tests.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger(__name__)

API_BASE = "https://api.themoviedb.org/3"
DEFAULT_CACHE = Path(__file__).parent / "cache" / "tmdb.json"

# The cache is committed daily, so it must stay small: full TMDB responses (entire cast & crew,
# every language's translation) grew it past 40 MB — headed for GitHub's 100 MB hard limit, which
# would make the daily push fail. Keep only the fields matching.py / ai_matcher.py read.
_SEARCH_FIELDS = ("id", "title", "original_title", "release_date", "popularity")
_MOVIE_FIELDS = ("id", "title", "original_title", "release_date", "poster_path", "overview", "runtime",
                 "vote_average", "vote_count", "original_language")
# Ratings drift (most while a film is new), so details older than this are refetched — only for
# films still being screened, since only those are looked up.
REFRESH_DAYS = 30
# Translations kept per film: English for every city's EN toggle, French for the Paris pages.
TRANSLATIONS = ("en", "fr")
# Poster languages kept: the details' default poster is Italian, so Paris needs its own. "xx" =
# a poster with no text (TMDB's null language), a good neutral fallback.
POSTER_LANGS = ("it", "fr", "en", "xx")


def _best_posters(d: dict[str, Any]) -> dict[str, str]:
    """Highest-voted poster path per language, from an `images` response."""
    best: dict[str, tuple[float, str]] = {}
    for img in (d.get("images") or {}).get("posters") or []:
        lang = img.get("iso_639_1") or "xx"
        score = (img.get("vote_average") or 0) * 1000 + (img.get("vote_count") or 0)
        if lang in POSTER_LANGS and img.get("file_path") and score >= best.get(lang, (-1, ""))[0]:
            best[lang] = (score, img["file_path"])
    return {lang: path for lang, (_, path) in best.items()}


def _slim_search(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: r.get(k) for k in _SEARCH_FIELDS} for r in results]


def _slim_movie(d: dict[str, Any], from_api: bool = False) -> dict[str, Any]:
    out = {k: d.get(k) for k in _MOVIE_FIELDS}
    out["genres"] = [{"id": g.get("id"), "name": g.get("name")} for g in d.get("genres") or []]
    crew = (d.get("credits") or {}).get("crew") or []
    out["credits"] = {"crew": [{"name": c.get("name"), "job": "Director"}
                               for c in crew if c.get("job") == "Director"]}
    out["translations"] = {"translations": [
        {"iso_639_1": t["iso_639_1"], "data": {"title": (t.get("data") or {}).get("title"),
                                               "overview": (t.get("data") or {}).get("overview")}}
        for t in (d.get("translations") or {}).get("translations") or []
        if t.get("iso_639_1") in TRANSLATIONS
    ]}
    # Marks which translation set this entry was fetched with, so entries cached before a language
    # was added get refetched once (an absent translation is otherwise indistinguishable).
    out["translation_langs"] = list(TRANSLATIONS) if from_api else d.get("translation_langs", [])
    # None = fetched before posters were kept (refetched once when online); {} = TMDB has none.
    out["posters"] = _best_posters(d) if from_api else d.get("posters")
    out["fetched"] = date.today().isoformat() if from_api else d.get("fetched")
    return out


class TMDBClient:
    def __init__(self, cache_path: Path = DEFAULT_CACHE, offline: bool = False) -> None:
        self.cache_path = cache_path
        self._migrated = False
        self._cache: dict[str, Any] = self._load_cache()
        self._dirty = self._migrated  # persist a slimmed cache even if no new lookups happen

        token = os.environ.get("TMDB_ACCESS_TOKEN")
        api_key = os.environ.get("TMDB_API_KEY")
        self._params: dict[str, str] = {}
        headers = {"Accept": "application/json"}
        if offline:
            self._online = False
        elif token:
            headers["Authorization"] = f"Bearer {token}"
            self._online = True
        elif api_key:
            self._params["api_key"] = api_key
            self._online = True
        else:
            self._online = False
            log.warning("No TMDB credentials set — running in cache-only mode.")
        self._client = httpx.Client(base_url=API_BASE, headers=headers, timeout=20.0)

    # ---- cache plumbing ----------------------------------------------------
    def _load_cache(self) -> dict[str, Any]:
        if not self.cache_path.exists():
            return {"search": {}, "movie": {}}
        cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
        # Migrate entries written before slimming existed (idempotent: slim(slim(x)) == slim(x)).
        search = {k: _slim_search(v) for k, v in cache.get("search", {}).items()}
        movie = {k: _slim_movie(v) for k, v in cache.get("movie", {}).items()}
        if search != cache.get("search") or movie != cache.get("movie"):
            self._migrated = True
        return {"search": search, "movie": movie}

    def save_cache(self) -> None:
        if not self._dirty:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        self._dirty = False

    def _request(self, path: str, params: dict[str, Any]) -> dict[str, Any] | None:
        if not self._online:
            return None
        try:
            resp = self._client.get(path, params={**self._params, **params})
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as exc:
            log.error("TMDB request failed (%s): %s", path, exc)
            return None

    # ---- API ---------------------------------------------------------------
    def search_movie(
        self, query: str, year: int | None = None, language: str = "it-IT", region: str = "IT",
    ) -> list[dict[str, Any]]:
        # Italian keys keep their original form so the existing cache stays valid.
        key = f"{query}|{year or ''}" + ("" if language == "it-IT" else f"|{language}")
        cached = self._cache["search"].get(key)
        if cached is not None:
            return cached
        params: dict[str, Any] = {"query": query, "language": language, "region": region}
        if year:
            params["year"] = year
        data = self._request("/search/movie", params)
        results = (data or {}).get("results", [])
        if data is not None:
            results = _slim_search(results)
            self._cache["search"][key] = results
            self._dirty = True
        return results

    def movie_details(self, tmdb_id: int) -> dict[str, Any] | None:
        key = str(tmdb_id)
        cached = self._cache["movie"].get(key)
        # Entries cached before French titles / per-language posters were kept lack them: refetch
        # once when online, else make do with what's cached.
        complete = cached is not None and cached.get("posters") is not None and \
            set(TRANSLATIONS) <= set(cached.get("translation_langs") or []) and \
            cached.get("vote_count") is not None and \
            (cached.get("fetched") or "") >= (date.today() - timedelta(days=REFRESH_DAYS)).isoformat()
        if cached is not None and (complete or not self._online):
            return cached
        data = self._request(
            f"/movie/{tmdb_id}", {"language": "it-IT", "append_to_response": "credits,translations,images",
                                  "include_image_language": ",".join(l if l != "xx" else "null" for l in POSTER_LANGS)}
        )
        if data is not None:
            data = _slim_movie(data, from_api=True)
            self._cache["movie"][key] = data
            self._dirty = True
        return data if data is not None else cached
