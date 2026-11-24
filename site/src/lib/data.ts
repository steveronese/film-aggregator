import fs from 'node:fs';
import path from 'node:path';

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

export type Language = 'original' | 'original_subbed' | 'dubbed' | 'unknown';

export interface Cinema {
  id: string;
  name: string;
  address?: string | null;
  lat?: number | null;
  lng?: number | null;
  website?: string | null;
  neighborhood?: string | null;
  category?: 'arthouse' | 'museum' | 'openair' | 'multiplex' | null;
}

export interface Film {
  tmdb_id: number;
  title: string;
  original_title?: string | null;
  italian_title?: string | null;
  year?: number | null;
  poster_path?: string | null;
  overview?: string | null;
  title_en?: string | null;
  overview_en?: string | null;
  runtime?: number | null;
  director?: string | null;
  genres: string[];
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

function load<T>(name: string): T {
  return JSON.parse(fs.readFileSync(path.join(DATA_DIR, name), 'utf-8')) as T;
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

export const getCinemas = (): Cinema[] =>
  load<Cinema[]>('cinemas.json').map((c) => ({ ...c, website: sanitizeUrl(c.website) }));
export const getFilms = (): Film[] => load<Film[]>('films.json');

// Today's date (YYYY-MM-DD) in Europe/Rome — the cinemas' timezone — so the "upcoming" cutoff is
// correct no matter where the build runs (local Mac vs. the UTC GitHub Actions runner).
function todayKeyRome(): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Europe/Rome', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date());
}

// Only expose screenings from today onward. Scrape-time already drops past showings, but filtering
// here too means the site degrades gracefully if the data ever goes stale (e.g. the refresh job
// stalls): it shows an honest empty state instead of months-old listings. Day-level (not instant)
// so earlier-today showtimes still appear.
export const getScreenings = (): Screening[] => {
  const cutoff = todayKeyRome();
  return load<Screening[]>('screenings.json')
    .filter((s) => s.start.slice(0, 10) >= cutoff)
    .map((s) => ({
      ...s,
      booking_url: sanitizeUrl(s.booking_url),
      source_url: sanitizeUrl(s.source_url),
    }));
};

// Unfiltered — for diagnostics/counts that need the raw file.
export const getAllScreenings = (): Screening[] => load<Screening[]>('screenings.json');

export function cinemasById(): Map<string, Cinema> {
  return new Map(getCinemas().map((c) => [c.id, c]));
}

export function filmsById(): Map<number, Film> {
  return new Map(getFilms().map((f) => [f.tmdb_id, f]));
}

export function screeningsByFilm(): Map<number, Screening[]> {
  const map = new Map<number, Screening[]>();
  for (const s of getScreenings()) {
    if (s.tmdb_id == null) continue;
    (map.get(s.tmdb_id) ?? map.set(s.tmdb_id, []).get(s.tmdb_id)!).push(s);
  }
  return map;
}

export function screeningsByCinema(): Map<string, Screening[]> {
  const map = new Map<string, Screening[]>();
  for (const s of getScreenings()) {
    (map.get(s.cinema_id) ?? map.set(s.cinema_id, []).get(s.cinema_id)!).push(s);
  }
  return map;
}

// ---- presentation helpers -------------------------------------------------

export function posterUrl(p?: string | null, size: 'w185' | 'w342' | 'w500' = 'w342'): string | null {
  return p ? `https://image.tmdb.org/t/p/${size}${p}` : null;
}

export function isOriginal(lang: Language): boolean {
  return lang === 'original' || lang === 'original_subbed';
}

export function langLabel(lang: Language): string | null {
  switch (lang) {
    case 'original': return 'VO';
    case 'original_subbed': return 'VO sub-ita';
    case 'dubbed': return 'ITA';
    default: return null;
  }
}

const dayTimeFmt = new Intl.DateTimeFormat('it-IT', {
  weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
});
const dateFmt = new Intl.DateTimeFormat('it-IT', {
  weekday: 'long', day: 'numeric', month: 'long',
});
const timeFmt = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit' });

export const fmtDayTime = (iso: string) => dayTimeFmt.format(new Date(iso));
export const fmtDate = (iso: string) => dateFmt.format(new Date(iso));
export const fmtTime = (iso: string) => timeFmt.format(new Date(iso));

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

// Compact venue name for tight spots (film cards, time chips): "Cinema Beltrade" → "Beltrade",
// "Cinema Godard – Fondazione Prada" → "Godard", "Cineteca Milano MIC (Museo …)" → "Cineteca MIC".
export function shortName(c: Pick<Cinema, 'name'>): string {
  return c.name
    .replace(/\s*\(.*\)\s*$/, '')
    .replace(/\s+[–-]\s+.*$/, '')
    .replace(/^Cineteca Milano /, 'Cineteca ')
    .replace(/^(Cinema|Multisala) /, '')
    .replace(/ (Multisala|spazioCinema|Filmcenter)$/i, '')
    .trim();
}
