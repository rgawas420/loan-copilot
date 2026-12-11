# Marketplace final testing report

Date: 2026-12-11. Branch `byok`. Not deployed.
Plan: MARKETPLACE_PROMPT.md, phases 1–6. Full route list: MARKETPLACE_SITEMAP.md.

## What was built

| Phase | Commits | Delivered |
| --- | --- | --- |
| 1–2 | cbebb83, 8a85153 | Public Marketplace at `/` and `/marketplace/...`; header, mega-menu, home page, footer. Sign-in moved to `/sign-in`, the workspace to `/copilot`; `/#/` workspace links unchanged |
| 3 | 101b1df, 8f4fc17 | Personal, Business, Home and LAP loan pages; own content for all 55 loan topic pages |
| 4 | ceda30e | Mutual Fund, Recurring Deposit, NPS, Credit Card Rewards, Business and LAP eligibility calculators; 5 bill payment guides |
| 5 | aa0d32d | Credit Score hub and 11 pages; Learn & Resources with 8 guides; fuller footer |
| 6 | this commit | SEO (titles, descriptions, canonical, Open Graph, structured data, sitemap, robots), 404s, page-level code splitting, this report |

113 public pages: home, 8 main pages, 55 loan topics, 25 calculators, 11 credit score pages, 5 bill guides, 8 articles.

## Responsive and route sweep

Every one of the 113 pages loaded in Chromium at five widths (1440, 1024, 768, 390 and 360 px): **565 page loads, 0 failures**. Each load checked:

| Check | Result |
| --- | --- |
| HTTP status 200 (direct load, as on refresh) | 565 / 565 |
| Exactly one `<h1>` | 565 / 565 |
| Browser title equals the page's own title | 565 / 565 |
| Meta description and canonical link present | 565 / 565 |
| No horizontal overflow | 565 / 565 |
| No script errors (the guest `/api/auth/me` 401 is expected and excluded) | 565 / 565 |
| Structured data (JSON-LD) parses | 565 / 565; present on all 113 pages |
| Internal links (every link on every page, desktop) point at a real page | 0 broken |

Screens were also reviewed by eye on desktop and phone for each new page type (calculators, bill guides, credit score pages, articles, menus, footer) during phases 4–6.

## SEO

- **Unique titles and descriptions** for all 113 pages, checked at build time (the build fails on a duplicate title or a missing description) and by `tests/test_marketplace_seo.py`. Descriptions stay within 160 characters.
- **In the HTML the server sends**, not only after JavaScript runs: title, description, canonical, robots, Open Graph. The browser then keeps them in step as the visitor moves between pages and adds the JSON-LD.
- **Structured data**: BreadcrumbList on every page but home (WebSite on home); FAQPage on pages that show FAQs.
- **Breadcrumbs** shown on every inner page; heading order h1 → h2 → h3.
- **404**: unknown `/marketplace/...` paths answer 404 with `noindex`.
- **robots.txt**: allows the site, disallows `/api/`, `/copilot`, `/sign-in`, `/classic`, `/docs`, `/redoc`, `/openapi.json`.
- **sitemap.xml**: all 113 pages. It is served only when `PUBLIC_BASE_URL` is set (see "Before go-live").

## Performance

- Each kind of inner page (loan pages, calculators, credit, learn, bills) is now its own file, loaded when first opened. The Marketplace bundle fell from 222 kB to 125 kB (37 kB gzipped); inner pages add 3–13 kB each.
- What the home page downloads, gzipped as Caddy serves it in production: **about 266 kB** (app bundle 159 kB, translations 38 kB, Marketplace 37 kB, CSS 31 kB). Local load: DOMContentLoaded about 65 ms on desktop.
- The home page's Copilot illustration loads lazily; the header logo has its width and height set.

## Automated tests

| Suite | Result |
| --- | --- |
| `tests/test_marketplace_seo.py` (new, 9 tests): head tags, escaping, 404, app paths unchanged, no page list, sitemap, robots, canonical, unique pages | 9 passed |
| E2E suite `tests/e2e` | see below |

E2E (2026-12-11): 103 passed, 2 skipped, 2 failed. Both failures came from rebuilding `frontend/dist` while the
suite was running (one test was served a half-written build). On a clean build both pass:
`test_e2e_staff.py` support manager test, and `test_e2e_chat_look.py` + `test_e2e_design_skin.py` (5 passed).

## Before go-live

1. **Set `PUBLIC_BASE_URL`** to the address search engines should use (e.g. `https://9paisa.com`). Without it, canonical links follow the address each visitor used (so `loan-guide.e-gp.in` and `9paisa.com` would both claim the pages) and `/sitemap.xml` answers 404.
2. Submit `https://<site>/sitemap.xml` in Google Search Console after deploying.
3. Offers and rates on the loan pages are sample data and are labelled so; replace them only with verified lender data.

## Known limits and recommendations

- **Main app bundle**: Marketplace visitors still download the signed-in app's main bundle (159 kB gzipped), because `App.jsx` loads the chat screen and sidebar eagerly. Loading those on demand would roughly halve the home page's JavaScript, but it changes how New Chat loads, which was kept out of scope. Worth a separate, tested change.
- **Phone header**: at 390 px and below, "Bill Payments" wraps to a second line of the menu. It works; a tighter layout is a design choice.
- **Home page articles section**: the plan's "latest articles" block on the home page is not added; `MarketplaceHome.jsx` has uncommitted edits by its owner.
- **Not built** (in MARKETPLACE_PROMPT.md, but need real integrations or data): credit cards, investments, insurance and comparison pages for cards, deposits and bonds; live lender offers, applications, bureau checks and payments. No page pretends these are live.
