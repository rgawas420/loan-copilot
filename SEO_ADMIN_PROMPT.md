# SEO and admin-managed content for the public Marketplace

Plan for improving search visibility of the public 9paisa Marketplace (`/`, `/marketplace/*`) and letting admins change
page content from the Admin console without a code change or deploy. Decided on 2026-12-13: stay on Vite + FastAPI
(no Next.js for now); keep the content in a store with its own API so a later move of the Marketplace to Next.js can
read the same content.

## Where we start (audit, 2026-12-13)

| Area | State | Gap |
|---|---|---|
| Title, description, canonical, Open Graph | In the server HTML for all 114 pages (`app/services/marketplace_seo.py`) | No `og:image`, no Twitter card |
| Page body (headings, text, FAQs) | Rendered by React in the browser only; the HTML has an empty `#root` | Crawlers that do not run JavaScript, AI search tools and link previews see no content |
| FAQ / breadcrumb JSON-LD | Added in the browser only (`seo.js` `structuredData`) | Should be in the server HTML |
| Sitemap | Every page | No `lastmod` |
| Domains | loan-guide.e-gp.in and 9paisa.com serve the same pages | Canonicals point to `PUBLIC_BASE_URL`; the old host should 301 for public pages |
| Content | Hard-coded in `frontend/src/marketplace/*.js` | Any wording change needs a developer and a deploy |

## Rules for every stage

- Nothing changes for a page an admin has not edited: the code's text stays the default.
- Admin edits are drafts until published; every publish is kept as a version that can be restored.
- Calculators and computed tables stay in code (their figures must match the calculator). Admins edit words, not maths.
- No fabricated trust signals through the editor either (reviews, ratings, customer counts, named experts that do not exist).
- Every admin action is in Activity (`accounts.log`).
- Tests for every stage; the golden tests are not needed (no answer logic changes).

## Stages

### Stage 1: server-rendered pages, server JSON-LD, SEO tab (BUILT 2026-12-13, committed 503041b)
Built as: `frontend/src/marketplace/prerender.jsx` + `scripts/seo-build.mjs` (114 pages to `dist/prerender/`),
`app/services/seo_admin.py` (store), `app/api/seo_admin.py` (`/api/admin/seo/*`), `marketplace_seo.render()` (body,
JSON-LD, edits), `frontend/src/components/SeoAdmin.jsx`; tests `tests/test_seo_admin.py`. Guide: `SEO_ADMIN.md`.

1. **Pre-rendering at build.** `npm run build` also builds an SSR bundle of the Marketplace and writes the HTML of every
   public page to `dist/prerender/`. The server puts it inside `#root`, so the first response contains the page's
   text. The browser app then mounts as today (the pre-rendered copy is kept hidden until it does, so there is no
   unstyled flash; crawlers read the HTML).
2. **JSON-LD from the server.** `seo-pages.json` also carries each page's breadcrumbs and FAQs; the server writes the
   BreadcrumbList / WebSite / FAQPage JSON-LD into the HTML.
3. **Admin > SEO tab.** Every public page with its title, description and status. Per page an admin can edit:
   title, meta description, H1, FAQs (add to or replace the page's own), hide from search (noindex), social preview
   image URL. Character counters, a Google-style preview, warnings (length, duplicates). Save draft, publish, discard
   draft, reset to the code's default, version history with restore.
4. **Published edits apply at once**, without a rebuild: the server applies them to the HTML it sends (title, meta,
   robots, `og:image`, JSON-LD, the H1 and FAQ inside the pre-rendered body) and passes them to the browser app,
   which shows the same H1 and FAQs. Noindex pages leave the sitemap.
5. **Canonical host redirect**, behind `SEO_CANONICAL_REDIRECT` (off): when on, `/marketplace/*` requested on any host
   other than `PUBLIC_BASE_URL` answers 301 to the same path there. `/` is never redirected (partners open the signed-in
   app at `/` on the old host, and a redirect would sign them out).

### Stage 2: section editor (BUILT 2026-12-13, committed 8285aef)
Built as: `<Editable>` / `<Intro>` in `seoContent.jsx` (37 pages, 311 sections; intro on 105 pages),
`app/services/seo_blocks.py` (section text to HTML and back, find / replace in the page), `blocks` and `texts` in the
SEO edit, the section editor in `SeoAdmin.jsx`; tests `tests/test_seo_blocks.py`. Sections with cards, timelines,
calculators or computed tables stay in code.
Edit the main text blocks of loan and calculator pages (intro paragraph, "What is…", criteria, documents, tips,
FAQs) in a simple rich-text editor; pages read named blocks from the content API with the code text as fallback.
Same draft / publish / versions model.

### Stage 3: Learn / blog editor (BUILT 2026-12-13, committed b7a0931)
Built as: `app/services/learn_articles.py` (store, article page from the Learn page's shell, list cards, Article JSON-LD),
`app/api/learn_admin.py` (`/api/admin/learn/*`), `seo_blocks.article_html` (`## ` sections), `dist/learn-articles.json`
(the code's articles), `LearnAdmin.jsx` + shared `FormattedTextEditor.jsx`, `LearnContext` in Learn.jsx; tests
`tests/test_learn_articles.py`. A published article with a code article's slug replaces it until unpublished.
Create, edit and publish guide articles (title, slug, category, summary, body in Markdown, FAQs, related links,
author / reviewer only if real). Published articles appear in Learn, the sitemap and JSON-LD (`Article`), and are
pre-rendered by the server from the stored body.

### Stage 4: re-render on publish (BUILT 2026-12-13, committed 967a773)
Server-side rendering of edited sections and articles into the HTML on publish (the Stage 1 pre-render covers the
build's text; Stage 2 blocks need it too).

As built: stages 2 and 3 already apply published edits to every page view (5 to 10 ms a page; patching all sections
of the largest page 1.4 ms), so no cache or publish-time job was added and production needs no Node. Stage 4 instead
proves crawlers get what visitors see: `scripts/render-check.mjs` renders pages with React from the data the server
embeds, and `tests/test_seo_render_parity.py` compares text, headings and links with the server's HTML for edited
pages, new and edited articles, the Learn list and pages without edits. Gaps it found, now fixed: "More guides" on
written articles; the Learn list's filters and edited cards; "More guides" on code articles once articles are
published; the byline date (UTC, fixed month names).

### Stage 5: SEO health and Search Console (BUILT 2026-12-13, not committed)
Built as: `app/services/seo_health.py` (report read from each page as served), `seo_settings` in seo_admin.py,
`/api/admin/seo/health` and `/settings`, `main.marketplace_html()` (one function for the route and the report),
Health and Settings views in `SeoAdmin.jsx`; tests `tests/test_seo_health.py`. Pages never edited here get no
`lastmod` (a deploy is not a content change). First report on the build: 0 errors, 53 titles over 60 characters,
15 pages under 300 words.
Admin report: missing or long titles and descriptions, duplicates, thin pages (< 300 words), broken internal links,
pages not updated in 90 days, noindex list. A field for the Google Search Console and Bing verification codes;
`lastmod` in the sitemap from the publish dates; default `og:image` and Twitter card.

### Later (not planned yet)
Hindi / Marathi page versions with `hreflang`; code-splitting the Marketplace bundle per page type; moving the public
Marketplace to Next.js if content volume grows (the content API stays the same).

## Content guidelines (for editors)
1. One target search phrase per page; never the same phrase on two pages.
2. Title 50–60 characters, phrase first, brand last ("… | 9paisa").
3. Meta description 120–155 characters, a benefit and a call to action, unique per page.
4. One H1 matching the phrase; H2s phrased as the questions people search.
5. Loan and calculator pages: 800+ words of useful text; 5–10 real FAQs written the way people search.
6. Link loan pages to their calculators and guides and back, with descriptive link text.
7. Show "Updated on" and review rates and rules every quarter; link RBI and official lender sources.
8. Publish 2–4 Learn guides a month aimed at specific long-tail searches.
