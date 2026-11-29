# Deploying SchermoMilano · ÉcranParis · ScreenLondon

The site is static and updates itself daily, with no machine of yours involved. Two pieces:

- **GitHub Actions** (`.github/workflows/scrape.yml`) — runs daily, scrapes every venue in both
  cities, matches against TMDB (optional AI fallback), validates the build, and commits the
  refreshed `data/`.
- **Cloudflare Pages** — connected to this repo via Git; rebuilds & deploys the Astro site on every
  push (including the daily data commits). Free.

## How it stays healthy unattended

- **Failure alerts:** if a daily run fails, the workflow opens a GitHub issue titled
  *"Daily refresh is failing"* (GitHub notifies you), comments on it for each further failure, and
  closes it automatically on the next successful run.
- **Graceful degradation:** one broken venue never sinks the run (`fetch_safe`); a venue that returns
  nothing keeps its last-known upcoming screenings; if the AI provider fails, matching falls back to
  fuzzy-only.
- **Site self-pruning:** pages hide past days/films in the browser even if a rebuild is missed, and
  show a "showtimes may be out of date" notice once data is 2+ days old.
- **AI is optional:** without an `AI_API_KEY` secret the run uses fuzzy matching only (~86% of
  screenings match); a key that expires or gets rate-limited trips a circuit breaker, not the run.
- **Bounded growth:** the committed TMDB cache keeps only the fields we use (~2 MB, not 40 MB).
- **Pinned majors:** Python deps are capped at their next major version; Node via `.nvmrc`.

## One-time setup

### 1. GitHub Actions secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**. Add (values are in
your local `.env`, which is gitignored):

| Name | Value |
|---|---|
| `TMDB_ACCESS_TOKEN` | your TMDB v4 read token |
| `SCRAPERAPI_KEY` | ScraperAPI key — fetches Cinema Godard through residential IPs, on Mondays only (other days reuse the last data; run the workflow manually with "Fetch Cinema Godard now" ticked to refresh it any day). Free tier is plenty: ~4–5 calls/month |

**Optional — AI title matching.** Resolves the messy listings fuzzy matching can't (a few calls a
day, well inside any free tier). Any OpenAI-compatible provider works: add the secret `AI_API_KEY`,
and under the **Variables** tab `AI_BASE_URL` (e.g. `https://api.groq.com/openai/v1`) and `AI_MODEL`
(e.g. `llama-3.3-70b-versatile`). Leave `AI_BASE_URL`/`AI_MODEL` unset to use Mistral's defaults.
(GitHub Models, used briefly, was retired by GitHub on 2026-07-30; the old `MISTRAL_API_KEY` is
rate-limited to 0 requests/min and can be deleted.)

### 2. Connect Cloudflare Pages
Cloudflare dashboard → **Workers & Pages → Create → Pages → Connect to Git** → pick
`steveronese/film-aggregator`, then:

- **Framework preset:** None
- **Build command:** `cd site && npm ci && npm run build`
- **Build output directory:** `site/dist`
- (Root directory: leave as `/`. Node version is pinned to 24 via `.nvmrc` — Astro 7 needs ≥ 22.23.
  Don't set a `NODE_VERSION` variable in Cloudflare, or it overrides `.nvmrc`.)

Save & deploy. Cloudflare gives you a `*.pages.dev` URL; add a custom domain later if you want.

### 3. Kick off the first data refresh
Repo → **Actions → "Scrape & publish" → Run workflow**. It scrapes, commits data, and the push
triggers a Cloudflare deploy. After that it runs automatically every morning (~05:00–06:00 Italy).

## Cities and venues

Each city is a venue registry, `scrapers/venues/<city>.yaml`, plus a line in `scrapers/cities.py`
(TMDB search language) and in `site/src/lib/cities.ts` (URL slugs, language, map centre, brand).

- **Milan** venues each have their own scraper (`scrapers/cinemas/`).
- **Milan** venues without a ticketing feed we can read use their own pages: Gregorianum
  (`gregorianum.py`, its two season pages), San Fedele (`sanfedele.py`, sanfedele.net — Webtic's API
  errors for it), Notorious Merlata (`notorious.py`, two weeks). Cinema Mexico's own site is down,
  so it falls back to mymovies, which only knows the current day.
- **Paris** venues all come from Allociné (`scrapers/cinemas/allocine.py`): every entry in
  `paris.yaml` with an `allocine` code is scraped. To pick up cinemas that open later, run
  `python scripts/build_paris_venues.py` — it appends venues new on Allociné (geocoded via the free
  French address API) and leaves existing entries, including your edits, alone. Check the new
  entries' `category`, then commit.

- **London** venues all come from Clusterflick's daily open-data release (one ~18 MB download,
  `scrapers/cinemas/clusterflick.py`; MIT, credited in the London footer). Only venues in
  `london.yaml` are kept; the run log lists showings at venues it doesn't know yet. To add them, run
  `python scripts/build_london_venues.py` (appends new venues with their borough via postcodes.io;
  edits to existing entries are kept), check the new `category`, and commit.

Old Milan-only URLs (`/film/…`, `/cinema/…`, `/calendario`, `/sale`, `/mappa`) redirect to
`/milano/…` via `site/public/_redirects`.

## Manual entries (museums, one-off screenings)

Venues with no scrapable programme can be added by hand in `scrapers/manual_screenings.yaml`
(edit it directly on GitHub and commit — that triggers a deploy):

```yaml
screenings:
  - cinema_id: godard
    raw_title: "Priscilla"
    start: "2026-06-15T20:30:00"
    language: "original_subbed"
```

## Optional: local refresh (launchd, on a Mac)

Not needed any more — the cloud job reaches every venue, Godard included. `scripts/weekly_refresh.sh`
and `scripts/com.schermomilano.refresh.plist` remain for running a refresh from a residential IP
(Playwright, `ENABLE_HEADLESS=1`). If used, the repo must live outside `~/Desktop`, `~/Documents`
and `~/Downloads` (macOS blocks launchd jobs there). Logs: `/tmp/schermomilano-refresh.log`.

## Notes
- TMDB/AI lookups are cached in `scrapers/cache/` (committed), so daily runs stay well within free tiers.
