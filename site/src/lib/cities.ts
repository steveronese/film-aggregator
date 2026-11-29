// The cities the site covers. Each lives under its own URL prefix (/milano/…, /paris/…) with its
// own default language, timezone, map centre and localized section slugs. The pipeline's side of a
// city is scrapers/cities.py + scrapers/venues/<id>.yaml; the ids must match.

export type CityId = 'milano' | 'paris' | 'london';
export type Lang = 'it' | 'fr' | 'en';
export type Section = 'calendar' | 'venues' | 'map';

export interface City {
  id: CityId;
  /** The city's own language: pages render in it; the toggle switches to English (none for London). */
  lang: Lang;
  locale: string;
  tz: string;
  /** Wordmark in the header, and the letter in its square mark / favicon. */
  brand: string;
  mark: string;
  name: Record<Lang, string>;
  center: [number, number];
  zoom: number;
  /** URL slug of each section, in the city's language. */
  slugs: Record<Section, string>;
  /** Query parameter the films page uses for the selected day. */
  dayParam: string;
  /** Venue lists: alphabetical, or by neighbourhood (Paris arrondissements read naturally). */
  venueOrder: 'name' | 'neighborhood';
  /** Theme colour (header mark, favicon, accents). */
  color: string;
  /** Where the listings come from, when it's a third party's data that asks for credit. */
  credit?: { name: string; url: string; license: string };
}

export const CITIES: Record<CityId, City> = {
  milano: {
    id: 'milano',
    lang: 'it',
    locale: 'it-IT',
    tz: 'Europe/Rome',
    brand: 'SchermoMilano',
    mark: 'S',
    name: { it: 'Milano', fr: 'Milan', en: 'Milan' },
    center: [45.4642, 9.19],
    zoom: 12,
    slugs: { calendar: 'calendario', venues: 'sale', map: 'mappa' },
    dayParam: 'giorno',
    venueOrder: 'name',
    color: '#d52b1e',
  },
  paris: {
    id: 'paris',
    lang: 'fr',
    locale: 'fr-FR',
    tz: 'Europe/Paris',
    brand: 'ÉcranParis',
    mark: 'É',
    name: { it: 'Parigi', fr: 'Paris', en: 'Paris' },
    center: [48.8589, 2.347],
    zoom: 12,
    slugs: { calendar: 'calendrier', venues: 'salles', map: 'carte' },
    dayParam: 'jour',
    venueOrder: 'neighborhood',
    color: '#1f3f94',
  },
  london: {
    id: 'london',
    lang: 'en',
    locale: 'en-GB',
    tz: 'Europe/London',
    brand: 'ScreenLondon',
    mark: 'L',
    name: { it: 'Londra', fr: 'Londres', en: 'London' },
    center: [51.5115, -0.122],
    zoom: 12,
    slugs: { calendar: 'calendar', venues: 'cinemas', map: 'map' },
    dayParam: 'day',
    venueOrder: 'neighborhood',  // by borough
    color: '#0f6b4f',
    credit: { name: 'Clusterflick', url: 'https://clusterflick.com/', license: 'MIT' },
  },
};

export const CITY_LIST: City[] = Object.values(CITIES);

export const LOCALES: Record<Lang, string> = { it: 'it-IT', fr: 'fr-FR', en: 'en-GB' };

export function cityPath(city: City, section?: Section): string {
  return section ? `/${city.id}/${city.slugs[section]}` : `/${city.id}/`;
}
export const filmPath = (city: City, tmdbId: number) => `/${city.id}/film/${tmdbId}`;
export const cinemaPath = (city: City, cinemaId: string) => `/${city.id}/cinema/${cinemaId}`;

export function getCity(id: string | undefined): City {
  const city = CITIES[id as CityId];
  if (!city) throw new Error(`Unknown city ${id}`);
  return city;
}
