import { defineConfig } from 'astro/config';

// Static output (default). `site` = the production URL (update if a custom domain is added).
export default defineConfig({
  site: 'https://film-aggregator.pages.dev',
  // Fetch a page as soon as a link is hovered or touched, so the click finds it already loaded.
  prefetch: { prefetchAll: true, defaultStrategy: 'hover' },
  // The stylesheet is ~4 KB gzipped: inline it so first paint doesn't wait on a second request.
  build: { inlineStylesheets: 'always' },
});
