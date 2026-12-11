// After `vite build`: write dist/seo-pages.json, the list of public Marketplace pages with their title and
// description. The server (app/main.py) uses it to put each page's own <title>, description, canonical and
// Open Graph tags into the HTML it sends, to answer unknown /marketplace paths with 404, and to build sitemap.xml.
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { marketplacePages } from "../src/marketplace/seo.js";

const pages = marketplacePages().map(({ path, title, description }) => ({ path, title, description }));
const titles = new Map();
for (const { path, title, description } of pages) {
  if (!description) throw new Error(`No description for ${path}`);
  if (titles.has(title)) throw new Error(`Duplicate title "${title}" on ${path} and ${titles.get(title)}`);
  titles.set(title, path);
}
const out = fileURLToPath(new URL("../dist/seo-pages.json", import.meta.url));
writeFileSync(out, JSON.stringify(pages, null, 1));
console.log(`seo-pages.json: ${pages.length} pages`);
