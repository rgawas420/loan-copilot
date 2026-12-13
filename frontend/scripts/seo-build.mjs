// After `vite build` and the SSR bundle (`vite build --ssr src/marketplace/prerender.jsx --outDir dist-ssr`):
//  - dist/seo-pages.json: every public Marketplace page with its title, description, breadcrumbs, FAQs, H1 and word
//    count. The server (app/main.py, app/services/marketplace_seo.py) uses it for each page's <title>, description,
//    canonical, Open Graph and JSON-LD, to answer unknown /marketplace paths with 404, for sitemap.xml, and as the
//    defaults Admin > SEO shows (SEO_ADMIN_PROMPT.md), with the page's editable sections and intro.
//  - dist/learn-articles.json: the Learn articles in code, for Admin > Learn articles (stage 3).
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
  // Same range as the Admin > SEO health report (TITLE_RANGE in app/services/seo_admin.py).
  if (title.length < 30 || title.length > 60) throw new Error(`Title on ${path} is ${title.length} characters, keep it 30-60: "${title}"`);
  if (titles.has(title)) throw new Error(`Duplicate title "${title}" on ${path} and ${titles.get(title)}`);
  titles.set(title, path);
  const html = await ssr.render(path);
  if (!html.includes("data-seo-h1")) throw new Error(`No <H1> on ${path}: render its heading with H1 from seoContent.jsx`);
  writeFileSync(outDir + prerenderFile(path), html);
  const h1 = text(html.match(/<h1[^>]*>([\s\S]*?)<\/h1>/)?.[1] ?? "");
  const main = html.match(/<main[^>]*>([\s\S]*?)<\/main>/)?.[1] ?? html;
  // Sections an admin can rewrite (<Editable> in seoContent.jsx), [name, label], and whether there is an <Intro>.
  const blocks = [...html.matchAll(/data-seo-block="([^"]+)" data-seo-label="([^"]*)"/g)].map(([, id, label]) => [id, text(label)]);
  const seen = new Set();
  for (const [id] of blocks) {
    if (seen.has(id)) throw new Error(`Two editable sections named "${id}" on ${path}: give each <Editable> its own block name`);
    seen.add(id);
  }
  if (html.split("data-seo-block=").length - 1 !== blocks.length) throw new Error(`An <Editable> on ${path} has no label`);
  pages.push({ path, title, description, breadcrumbs, faq, h1, words: text(main).split(" ").filter(Boolean).length,
    blocks, intro: html.includes('data-seo-text="intro"') });
}
writeFileSync(fileURLToPath(new URL("../dist/seo-pages.json", import.meta.url)), JSON.stringify(pages, null, 1));
// The Learn articles in code (articles.js): Admin > Learn articles shows them and starts an edit from their text.
writeFileSync(fileURLToPath(new URL("../dist/learn-articles.json", import.meta.url)), JSON.stringify(ssr.articles, null, 1));
console.log(`seo-pages.json and prerender/: ${pages.length} pages`);
