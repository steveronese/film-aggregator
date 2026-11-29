import fs from 'node:fs';
import path from 'node:path';
import type { City, CityId, Lang } from './cities';
import { t } from './i18n';

// data/*.json lives at the repo root, alongside the site/ directory. Found by walking up from the
// build's working directory rather than from import.meta.url: Astro bundles this module into
// dist/.prerender/chunks/ at build time, so a path relative to the source file breaks.
function findDataDir(): string {
  for (let dir = process.cwd(); ; dir = path.dirname(dir)) {
    const candidate = path.join(dir, 'data');
    if (fs.existsSync(path.join(candidate, 'screenings.json'))) return candidate;
    if (path.dirname(dir) === dir) throw new Error(`data/screenings.json not found above ${process.cwd()}`);
  }
}
const DATA_DIR = findDataDir();

// 'local' = a film in the city's own language shown as made (a French film in Paris): neither VO
// nor dubbed. See scrapers/models.py.
export type Language = 'original' | 'original_subbed' | 'dubbed' | 'local' | 'unknown';
export type Category = 'arthouse' | 'museum' | 'openair' | 'community' | 'multiplex';

export interface Cinema {
  id: string;
  city: CityId;
  name: string;
  address?: string | null;
  lat?: number | null;
  lng?: number | null;
  website?: string | null;
  neighborhood?: string | null;
  category?: Category | null;
}

export interface Film {
  tmdb_id: number;
  title: string; // Italian (TMDB it-IT)
  original_title?: string | null;
  italian_title?: string | null;
  year?: number | null;
  poster_path?: string | null; // Italian poster
  poster_path_fr?: string | null;
  poster_path_en?: string | null;
  rating?: number | null; // TMDB audience score, 0-10
  rating_count?: number | null;
  overview?: string | null;
  title_en?: string | null;
  overview_en?: string | null;
  title_fr?: string | null;
  overview_fr?: string | null;
  runtime?: number | null;
  director?: string | null;
  genres: string[];
  genre_ids?: number[];
}

export interface Screening {
  cinema_id: string;
  tmdb_id: number | null;
  raw_title: string;
  start: string; // ISO local datetime
  hall?: string | null;
  language: Language;
  booking_url?: string | null;
  source_url?: string | null;
}

// Every page of every city reads the same few files, so parse each once per version of the file
// (keyed on mtime: the dev server keeps this module alive while a scrape rewrites data/).
const loaded = new Map<string, { mtime: number; value: unknown }>();
function load<T>(name: string): T {
  const file = path.join(DATA_DIR, name);
  const mtime = fs.statSync(file).mtimeMs;
  const hit = loaded.get(name);
  if (hit?.mtime === mtime) return hit.value as T;
  const value = JSON.parse(fs.readFileSync(file, 'utf-8'));
  loaded.set(name, { mtime, value });
  return value as T;
}

// Scraped/external URLs (booking links, cinema websites) end up in href attributes. Allow only
// http(s) so a malicious or malformed listing can't inject a `javascript:` / `data:` URL (stored
// XSS on click). Returns the URL unchanged if safe, else null. Centralised here so every consumer
// (ScreeningList, cinema pages, …) is protected at the source.
export function sanitizeUrl(u?: string | null): string | null {
  if (!u) return null;
  try {
    const proto = new URL(u.trim()).protocol;
    return proto === 'http:' || proto === 'https:' ? u.trim() : null;
  } catch {
    return null; // not an absolute URL we can vet — drop it
  }
}

/** All venues, or one city's. */
export const getCinemas = (city?: City): Cinema[] =>
  load<Cinema[]>('cinemas.json')
    .filter((c) => !city || (c.city ?? 'milano') === city.id)
    .map((c) => ({ ...c, city: c.city ?? 'milano', website: sanitizeUrl(c.website) }));
export const getFilms = (): Film[] => load<Film[]>('films.json');

// Today's date (YYYY-MM-DD) in the city's timezone, so the "upcoming" cutoff is correct no matter
// where the build runs (local Mac vs. the UTC GitHub Actions runner).
export function todayKey(tz: string): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date());
}

// One city's screenings from today onward. Scrape-time already drops past showings, but filtering
// here too means the site degrades gracefully if the data ever goes stale (e.g. the refresh job
// stalls): it shows an honest empty state instead of months-old listings. Day-level (not instant)
// so earlier-today showtimes still appear.
export const getScreenings = (city: City): Screening[] => {
  const cutoff = todayKey(city.tz);
  const venues = new Set(getCinemas(city).map((c) => c.id));
  return load<Screening[]>('screenings.json')
    .filter((s) => venues.has(s.cinema_id) && s.start.slice(0, 10) >= cutoff)
    .map((s) => ({
      ...s,
      booking_url: sanitizeUrl(s.booking_url),
      source_url: sanitizeUrl(s.source_url),
    }));
};

export function cinemasById(city?: City): Map<string, Cinema> {
  return new Map(getCinemas(city).map((c) => [c.id, c]));
}

export function filmsById(): Map<number, Film> {
  return new Map(getFilms().map((f) => [f.tmdb_id, f]));
}

export function screeningsByFilm(city: City): Map<number, Screening[]> {
  const map = new Map<number, Screening[]>();
  for (const s of getScreenings(city)) {
    if (s.tmdb_id == null) continue;
    (map.get(s.tmdb_id) ?? map.set(s.tmdb_id, []).get(s.tmdb_id)!).push(s);
  }
  return map;
}

export function screeningsByCinema(city: City): Map<string, Screening[]> {
  const map = new Map<string, Screening[]>();
  for (const s of getScreenings(city)) {
    (map.get(s.cinema_id) ?? map.set(s.cinema_id, []).get(s.cinema_id)!).push(s);
  }
  return map;
}

// ---- per-language film text -----------------------------------------------

/** The film's title as listed in that language: Italian (TMDB's it-IT title), French (TMDB's
 *  French translation, else the original), English (translation, else original). */
export function filmTitle(f: Film, lang: Lang): string {
  if (lang === 'fr') return f.title_fr || f.original_title || f.title;
  if (lang === 'en') return f.title_en || f.original_title || f.title;
  return f.title;
}

/** The synopsis in a language, falling back (English, French, Italian) so no film page goes
 *  without one: TMDB lacks an Italian synopsis for about a third of what's showing. Returns the
 *  language actually used, for the `lang` attribute. */
export function filmOverview(f: Film, lang: Lang): { text: string; lang: Lang } | null {
  const by: Record<Lang, string | null | undefined> = { it: f.overview, fr: f.overview_fr, en: f.overview_en };
  for (const l of [lang, 'en', 'fr', 'it'] as Lang[]) {
    if (by[l]) return { text: by[l]!, lang: l };
  }
  return null;
}

// TMDB's fixed movie-genre list, so genres read in the page's language (the pipeline stores ids).
const GENRES: Record<number, Record<Lang, string>> = {
  28: { it: 'Azione', fr: 'Action', en: 'Action' },
  12: { it: 'Avventura', fr: 'Aventure', en: 'Adventure' },
  16: { it: 'Animazione', fr: 'Animation', en: 'Animation' },
  35: { it: 'Commedia', fr: 'Comédie', en: 'Comedy' },
  80: { it: 'Crime', fr: 'Crime', en: 'Crime' },
  99: { it: 'Documentario', fr: 'Documentaire', en: 'Documentary' },
  18: { it: 'Dramma', fr: 'Drame', en: 'Drama' },
  10751: { it: 'Famiglia', fr: 'Familial', en: 'Family' },
  14: { it: 'Fantasy', fr: 'Fantastique', en: 'Fantasy' },
  36: { it: 'Storia', fr: 'Histoire', en: 'History' },
  27: { it: 'Horror', fr: 'Horreur', en: 'Horror' },
  10402: { it: 'Musica', fr: 'Musique', en: 'Music' },
  9648: { it: 'Mistero', fr: 'Mystère', en: 'Mystery' },
  10749: { it: 'Romance', fr: 'Romance', en: 'Romance' },
  878: { it: 'Fantascienza', fr: 'Science-fiction', en: 'Science Fiction' },
  10770: { it: 'Film TV', fr: 'Téléfilm', en: 'TV Movie' },
  53: { it: 'Thriller', fr: 'Thriller', en: 'Thriller' },
  10752: { it: 'Guerra', fr: 'Guerre', en: 'War' },
  37: { it: 'Western', fr: 'Western', en: 'Western' },
};

/** Genre labels in the city's language and English (falls back to the stored Italian names). */
export function filmGenres(f: Film, lang: Lang): { local: string; en: string }[] {
  if (f.genre_ids?.length) {
    return f.genre_ids.filter((id) => GENRES[id]).map((id) => ({ local: GENRES[id][lang], en: GENRES[id].en }));
  }
  return f.genres.map((g) => ({ local: g, en: g }));
}

// ---- presentation helpers -------------------------------------------------

export function posterUrl(p?: string | null, size: 'w185' | 'w342' | 'w500' = 'w342'): string | null {
  return p ? `https://image.tmdb.org/t/p/${size}${p}` : null;
}

/** The film's poster in a language: Paris gets the French one, English visitors the English one
 *  (the pipeline falls back to a textless, then the Italian poster when TMDB has none). */
export function filmPoster(f: Film, lang: Lang, size: 'w185' | 'w342' | 'w500' = 'w342'): string | null {
  const path = lang === 'fr' ? f.poster_path_fr : lang === 'en' ? f.poster_path_en : null;
  return posterUrl(path ?? f.poster_path, size);
}

/** Attributes that let the language toggle swap a poster: only set when English differs. */
export function posterSwap(f: Film, lang: Lang, size: 'w185' | 'w342' | 'w500' = 'w342'): Record<string, string> {
  const local = filmPoster(f, lang, size);
  const en = filmPoster(f, 'en', size);
  return local && en && en !== local ? { 'data-src-local': local, 'data-src-en': en } : {};
}

/** Shown in the original language (the VO filter): a foreign film undubbed, subtitled or not. */
export function isOriginal(lang: Language): boolean {
  return lang === 'original' || lang === 'original_subbed';
}

// Formatters in the city's locale. Pages render these server-side; the layout's language toggle
// re-renders [data-date]/[data-dt] in the visitor's chosen language.
const fmtCache = new Map<string, Intl.DateTimeFormat>();
function fmt(locale: string, opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = locale + JSON.stringify(opts);
  if (!fmtCache.has(key)) fmtCache.set(key, new Intl.DateTimeFormat(locale, opts));
  return fmtCache.get(key)!;
}
export const fmtDayTime = (iso: string, locale: string) =>
  fmt(locale, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(iso));
export const fmtDate = (iso: string, locale: string) =>
  fmt(locale, { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date(iso));
export const fmtTime = (iso: string, locale: string) =>
  fmt(locale, { hour: '2-digit', minute: '2-digit' }).format(new Date(iso));

export const dayKey = (iso: string) => iso.slice(0, 10);

export function sortByStart(list: Screening[]): Screening[] {
  return [...list].sort((a, b) => a.start.localeCompare(b.start));
}

export function groupByDay(list: Screening[]): [string, Screening[]][] {
  const groups = new Map<string, Screening[]>();
  for (const s of sortByStart(list)) {
    const k = dayKey(s.start);
    (groups.get(k) ?? groups.set(k, []).get(k)!).push(s);
  }
  return [...groups.entries()];
}

// Venue grouping used by the venues page, the venue filters and the map legend.
export const CATEGORY_ORDER: Category[] = ['arthouse', 'museum', 'openair', 'community', 'multiplex'];

export function sortVenues(list: Cinema[], city: City): Cinema[] {
  const coll = new Intl.Collator(city.locale, { numeric: true, sensitivity: 'base' });
  return [...list].sort((a, b) => city.venueOrder === 'neighborhood'
    ? coll.compare(a.neighborhood ?? '~', b.neighborhood ?? '~') || coll.compare(a.name, b.name)
    : coll.compare(a.name, b.name));
}

/** Venues grouped by category (fixed order), each group sorted per the city's venue order. */
export function venuesByCategory(list: Cinema[], city: City): { key: Category; venues: Cinema[] }[] {
  return CATEGORY_ORDER
    .map((key) => ({ key, venues: sortVenues(list.filter((c) => (c.category ?? 'multiplex') === key), city) }))
    .filter((g) => g.venues.length > 0);
}

// Compact venue name for tight spots (film cards, time chips): "Cinema Beltrade" → "Beltrade",
// "Cinema Godard – Fondazione Prada" → "Godard", "Cineteca Milano MIC (Museo …)" → "Cineteca MIC",
// "Le Champo - Espace Jacques Tati" → "Le Champo", "Pathé Alésia - Dolby Cinema" → "Pathé Alésia".
export function shortName(c: Pick<Cinema, 'name'>): string {
  return c.name
    .replace(/\s*\(.*\)\s*$/, '')
    .replace(/\s+[–-]\s+.*$/, '')
    .replace(/^Cineteca Milano /, 'Cineteca ')
    .replace(/^(Cinema|Multisala) /, '')
    .replace(/ (Multisala|spazioCinema|Filmcenter)$/i, '')
    .trim();
}

// ---- ratings -----------------------------------------------------------------

/** Below this many votes a TMDB score is noise (a handful of early votes can read 10/10). */
export const MIN_VOTES = 25;

/** The film's TMDB audience score if enough people voted, else null. */
export function filmRating(f: Film): number | null {
  return f.rating != null && (f.rating_count ?? 0) >= MIN_VOTES ? f.rating : null;
}

/** Letterboxd resolves TMDB ids to its own film pages, so we can link without a lookup. */
export function letterboxdUrl(f: Film): string {
  return `https://letterboxd.com/tmdb/${f.tmdb_id}/`;
}

// ---- day names, as the page scripts write them -----------------------------------------------
// The films page relabels days in the visitor's language and clock ("Today", "Tomorrow"). Render
// the same words at build time, so a visitor on the build's day sees no text change on load.

export function dayName(day: string, city: City, lang: Lang, style: 'short' | 'long'): string {
  const today = todayKey(city.tz);
  const tomorrow = new Date(Date.parse(today + 'T12:00:00Z') + 864e5).toISOString().slice(0, 10);
  if (day === today) return t(lang, 'day.today');
  if (day === tomorrow) return t(lang, 'day.tomorrow');
  return fmt(LOCALE_OF[lang], style === 'short' ? { weekday: 'short' } : { weekday: 'long', day: 'numeric', month: 'long' })
    .format(new Date(day + 'T12:00:00'));
}
const LOCALE_OF: Record<Lang, string> = { it: 'it-IT', fr: 'fr-FR', en: 'en-GB' };
