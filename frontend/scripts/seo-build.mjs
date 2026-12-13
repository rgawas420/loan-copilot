// After `vite build` and the SSR bundle (`vite build --ssr src/marketplace/prerender.jsx --outDir dist-ssr`):
//  - dist/seo-pages.json: every public Marketplace page with its title, description, breadcrumbs, FAQs, H1 and word
//    count. The server (app/main.py, app/services/marketplace_seo.py) uses it for each page's <title>, description,
//    canonical, Open Graph and JSON-LD, to answer unknown /marketplace paths with 404, for sitemap.xml, and as the
//    defaults Admin > SEO shows (SEO_ADMIN_PROMPT.md).
//  - dist/prerender/<page>.html: the page's HTML as the app first draws it, which the server puts inside #root.
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";

const ssr = await import(pathToFileURL(fileURLToPath(new URL("../dist-ssr/prerender.js", import.meta.url))).href);

// "/" -> index.html, "/marketplace/home-loan" -> marketplace__home-loan.html (app/services/marketplace_seo.py: same rule)
export const prerenderFile = (path) => (path === "/" ? "index" : path.slice(1).replaceAll("/", "__")) + ".html";

const text = (html) => html.replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&#x27;|&#39;/g, "'")
  .replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/\s+/g, " ").trim();

const outDir = fileURLToPath(new URL("../dist/prerender/", import.meta.url));
mkdirSync(outDir, { recursive: true });

const pages = [];
const titles = new Map();
for (const { path, title, description, breadcrumbs, faq } of ssr.marketplacePages()) {
  if (!description) throw new Error(`No description for ${path}`);
  if (titles.has(title)) throw new Error(`Duplicate title "${title}" on ${path} and ${titles.get(title)}`);
  titles.set(title, path);
  const html = await ssr.render(path);
  if (!html.includes("data-seo-h1")) throw new Error(`No <H1> on ${path}: render its heading with H1 from seoContent.jsx`);
  writeFileSync(outDir + prerenderFile(path), html);
  const h1 = text(html.match(/<h1[^>]*>([\s\S]*?)<\/h1>/)?.[1] ?? "");
  const main = html.match(/<main[^>]*>([\s\S]*?)<\/main>/)?.[1] ?? html;
  pages.push({ path, title, description, breadcrumbs, faq, h1, words: text(main).split(" ").filter(Boolean).length });
}
writeFileSync(fileURLToPath(new URL("../dist/seo-pages.json", import.meta.url)), JSON.stringify(pages, null, 1));
console.log(`seo-pages.json and prerender/: ${pages.length} pages`);
