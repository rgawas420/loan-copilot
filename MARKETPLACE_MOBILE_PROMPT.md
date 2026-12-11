# Redesign the 9paisa Marketplace for phones in the Paisabazaar mobile style

Work on the `byok` branch, in `frontend/src/marketplace/` only. Read this whole prompt first, then do Stage 0 and stop
for the user's decisions.

## Objective

The public Marketplace (`/` and `/marketplace/...`, 114 pages) already follows the Paisabazaar desktop style
(`DESIGN_REFRESH_PROMPT.md`, `MARKETPLACE_PROMPT.md`). On phones it is only "made to fit": the desktop layout shrunk,
plus a ☰ menu (cc3aa58). Make the phone view a designed mobile experience, modelled on how the Paisabazaar mobile
website looks and behaves: its colours, fonts, spacing, header, two-level menu, product tiles, calculator cards,
content lists, FAQ cards, footer and sticky bars.

The user supplied 21 phone screenshots of paisabazaar.com (2026-12-11, Android Chrome, 360 CSS px wide). The
measurements below come from them (screenshot px ÷ 2, accurate to about ±2px). Confirm them on the live site in
Stage 0.

## What "like Paisabazaar" means, and what it does not

Copy the **style and the interaction patterns**: colours, type scale, corner radii, borders, shadows, spacing, how
the menu opens, how a calculator card is built, how lists and FAQs look.

Never copy, in any form:
- Paisabazaar's name, logo, tagline ("Har Sapna Hoga Sach"), wording, page copy, FAQ text, images, illustrations,
  icons or the celebrity in its ad banner. The brand stays **9PAISA**: its logo (`assets/logo-mark.png`), its name
  and its own text. Icons stay our own (text glyphs or simple inline SVG drawn by us).
- Bank logos (HDFC, ICICI, Axis, ...). Lenders stay text-only "Sample Lender A/B/..." and every offer stays labelled
  as **sample data** (`MARKETPLACE_PROMPT.md`).
- Real offers or claims: no "Get up to ₹50 lakh at 9.99%", "30+ banks", "highest approval", "assured cashback",
  "lifetime free" or "free credit score". 9paisa makes no lending offer, takes no bill payment and does not pull
  credit scores.
- Anything that collects payment details, PAN or a credit-score pull, and app-store badges for an app that is not
  published.
- A one-for-one copy of any page layout. Use the same building blocks, arranged for our own content.

## Scope

**In scope:** every Marketplace page at **760px wide and below** (`marketplaceMobile.css` breakpoint): header and
menu, home, loan product pages (`LoanProductPage`, `pl-*`), loan topic pages (`LoanLanding`, `bl-*`), every
calculator (EMI, eligibility, prepayment, FD/RD/SIP/NPS/GST/mutual fund/tractor/compact EMI, `CalculatorSlider`),
Credit Score, Learn, Bill Payments, the 404 page and the footer.

**Out of scope (must not change):**
- Desktop and tablet above 760px: pixel-identical to today. Check this with screenshots before and after.
- The Copilot app (`/sign-in`, `/copilot`, New Chat, Document Chat, admin), `skin-pb.css`, `styles.css`.
- Page text, routes, SEO metadata (`seo.js`, `seo-build.mjs`), calculator maths (`calculators.js`).
- The Sign In / Sign Out behaviour (cc3aa58) and the "Continue in Loan Copilot" links.

## The Paisabazaar mobile style (from the screenshots)

### Fonts
- **Poppins** for all text (already loaded). Body 15px / line-height 1.6, colour `#333` on white.
- **Roboto Serif**, bold, for page titles and section headings: H1 ~26-28px / 1.3, H2 ~24-26px / 1.3, sometimes
  italic in hero banners.
- Section labels on the home page: Poppins 500, ~16-18px, UPPERCASE ("RECOMMENDED PRODUCTS" style).
- Small labels: 12-13px grey `#6b7280`; badges 10-11px bold.

### Colours (map to the tokens we already have; do not add near-duplicates)
| Use | Paisabazaar look | 9paisa token |
|---|---|---|
| Links, active tab, buttons, slider, check icons | bright blue | `--link` / `--accent` (#0066ff) |
| Main action on a page (one per screen) | solid blue, full width | `.mp-button` (blue); violet `--cta` only where today's desktop page already uses it |
| Page background between cards | very light grey-blue `#f4f6fa` | `--surface` (or a new `--mp-page-bg` if no match) |
| Tinted bands (result header, tab bar, calculator section) | light blue `#eef4fd` / `#f3f7fd` | `--accent-soft` |
| Card border | `#dde3ec`, 1px | `--line` / `--line-accent` |
| Badges on product tiles | green pill, white text | `--ok` |
| Footer | dark navy with a lighter navy bottom band | `--footer-bg` (#0e0f20) + `--footer-band` |
| Disclaimer text | grey italic | `--muted` |

### Shapes, spacing
- Gutter 16px. Cards: white, 1px border, radius 12-16px, no heavy shadow. Sections 32-40px apart.
- Buttons: 8px radius; primary 48-52px tall, full width in cards; outlined "Sign In" 8px radius, ~44px.
- Pills/chips (amount presets, filters, "View breakdown"): fully rounded, 1px border, selected = blue border + light
  blue fill.
- Touch targets ≥ 44px. Menu rows ~56px.

### Components to build (9paisa versions)
1. **Header (sticky, white, ~56px):** ☰ on the **left** (three thin lines, 44px target), 9paisa logo next to it,
   Sign In / Sign Out outlined button on the right. No quick-links bar on phones.
2. **Menu drawer from the left (~85% wide, white, dimmed page behind):**
   - Level 1: logo at the top, then one row per section (Credit Score, Loans, Calculators, Bill Payments, Learn):
     outline icon (ours), label ~17px, chevron right, thin divider.
   - Level 2 (tap a row): a light grey header band with ← back and the section title; a narrow **icon rail on the
     left** (one icon per level-1 section, active one blue with a blue bar on its left edge) so the user can jump
     between sections; on the right the plain link list. Long sections group their links under **+ / −
     accordions** (e.g. Calculators: Investment, Loan EMI, Loan eligibility).
   - Replaces today's right-side accordion panel (`MarketplaceMobileMenu.jsx`); keep its good behaviour: Escape,
     backdrop and links close it, focus returns to ☰, body scroll locked, current page highlighted, opens on the
     current page's section.
3. **Home:**
   - Hero carousel as full-width banners (our own gradient backgrounds, serif headline, one white full-width
     button, dots under it). Content stays ours: credit-score guide, EMI tools, Loan Copilot.
   - Product sections as **white rounded cards on the grey page**, uppercase title, a **4-column grid of round icon
     tiles** (~64px circles, light grey fill and border, our icon), label under it in 2 lines, optional small green
     pill overlapping the circle bottom with honest text ("Free tool", "Guide", "New"), never offer claims.
     Sections from our existing content: Loans, Calculators, Credit score guides, Bill payment guides.
   - "Plan smart with calculators": light blue band, serif heading, **horizontally scrolling cards** (~85% wide, the
     next one peeking) each with a tinted header and list rows with chevrons, plus a thin scroll-progress bar.
4. **Loan product and topic pages:**
   - Serif H1 with the body intro under it; a row of 4 feature icons with short labels split by thin vertical lines.
   - A **sticky in-page tab bar** under the header (light blue band; "EMI calculator", "Compare examples", "Who can
     apply", "FAQs" ...): horizontally scrollable, active tab blue with a 3px underline, ‹ › buttons at the ends,
     updates as the user scrolls (IntersectionObserver), taps scroll to the section.
   - Breadcrumb: blue links separated by " / ", current page grey.
5. **Calculator card:**
   - White card, 16px radius, 1px border. Result header band in light blue ("Your monthly EMI" + large bold
     amount) with an outlined pill "View breakdown" that expands the breakdown.
   - Each field: grey label on the left, value on the right as an underlined input (keep `editableUnit`); preset
     amount pills under it; a slider with a thick blue track (~6px), white thumb with a blue ring; min and max in
     small grey under the ends.
   - Eligibility result row ("You are eligible for" + bold amount), then a full-width blue button (our existing
     "Continue in Loan Copilot" target), then the disclaimer in grey italic.
   - Today's separate sample-lender list stays sample data; if shown as chips, text-only, horizontally scrolling.
6. **Content:** bullet lists become rows with a **blue filled round check icon** (~22px) and nested lists indented;
   "Do / Don't" style lists where our content already has them; "Important note" boxes; serif H2.
7. **FAQ:** each question a **separate white card** (1px border, 12px radius, 16px padding), question ~16px, blue
   "+" that turns into "−" when open, on the grey page background.
8. **Footer (navy):** link columns that scroll sideways on phones instead of stacking into a long list; a lighter
   navy bottom band with two columns of small links; the disclaimer last. No app badges or social links unless the
   user supplies real ones.
9. **Sticky bottom bar:** our existing "Planning a personal loan? Estimate your EMI" bar restyled as a rounded-top
   band with a small collapse handle (chevron tab) that hides it for the session; no person image. A round
   back-to-top button bottom right after one screen of scrolling. Both respect the safe-area inset and never cover
   the menu drawer.
10. A dismissable top strip is allowed only for something true (e.g. "Try Loan Copilot free"); skip it otherwise.

## How the Marketplace works today (facts from the repo, 2026-12-11)
- `Marketplace.jsx` renders the header, `MarketplaceMenu` (desktop mega menu), `MarketplaceMobileMenu` (☰, ≤760px),
  the page and `MarketplaceFooter`. Inner pages are lazy chunks with their own CSS files.
- `marketplaceMobile.css` holds the ≤760px rules and is imported right after `marketplace.css`; every rule starts
  with `.mp` so lazily loaded page CSS (single-class selectors) cannot override it. Put new phone rules there (or in
  more `marketplaceMobile*.css` files imported the same way), all inside `@media (max-width: 760px)`.
- Tokens come from `skin-pb.css` (`--link`, `--accent`, `--accent-soft`, `--cta`, `--line`, `--line-accent`,
  `--ok`, `--muted`, `--footer-bg`, `--font`, `--font-display`). The Marketplace always uses the skin.
- `accountHref` = Copilot link for page buttons; `authHref` + `onAccount` = header/menu/footer Sign In / Sign Out.

## Stages

### Stage 0: Audit and decisions (no code)
- Open paisabazaar.com in Chrome at 360 and 412px wide (Claude in Chrome) and confirm the measurements above with
  computed styles; record any differences.
- Screenshot the 9paisa Marketplace today at 360/390/412 (home, a loan product page, a topic page, EMI and
  eligibility calculators, Credit Score, Learn, Bill Payments, 404, footer, menu) into the scratchpad.
- Write `MARKETPLACE_MOBILE_AUDIT.md`: token map, component-by-component gap list, risks.
- Bring these decisions to the user, then stop:
  1. Menu: left drawer with icon rail (as described) vs keep today's right-side accordion and only restyle it.
  2. Home tile badges: which honest labels, or none.
  3. Sticky in-page tab bar on product pages: yes/no, and which sections.
  4. Footer columns: sideways scroll vs stacked accordions.
  5. Top strip: none, or which true message.

### Stage 1: Mobile tokens, header, menu drawer
### Stage 2: Home (banners, product tile cards, calculator carousel)
### Stage 3: Loan product and topic pages (feature row, sticky tab bar, breadcrumb, content lists)
### Stage 4: Calculator cards (all calculator types, sliders, pills, result band, breakdown)
### Stage 5: Credit Score, Learn, Bill Payments, FAQ cards, 404, footer, sticky bottom bar, back-to-top
### Stage 6: Verification
- All 114 pages (`frontend/dist/seo-pages.json`) at 360, 390, 412 and 760px: status 200, no sideways scroll, no
  console errors, one H1.
- Above 760px: screenshots of home, a product page, a calculator and the footer at 1024 and 1440 identical to the
  Stage 0 shots.
- Contrast 4.5:1 for text (3:1 large), touch targets ≥ 44px, visible focus outline, works with keyboard and screen
  reader (drawer is a dialog; tabs are links/buttons with `aria-current`), `prefers-reduced-motion` respected.
- Tests: `tests/test_marketplace_seo.py`, `tests/e2e/test_e2e_marketplace_account.py`, and a new
  `tests/e2e/test_e2e_marketplace_mobile.py` (menu levels and back, tab bar scroll-spy, calculator still
  calculates, sticky bar collapse). Never run the golden tests without the user's OK.
- `MARKETPLACE_MOBILE.md`: what changed, before/after screenshots list, how to roll back.

## Rules
- Stop after each stage, report what changed and the screenshots checked, and wait for "next stage".
- Commit only when the user asks, and only your own changes; the user edits Marketplace files in parallel. Never use
  `git stash`. Never deploy unless asked.
- No new dependencies, no new fonts, no images taken from Paisabazaar. Our own icons only.
- Keep the copy honest: sample data labelled, no offers, no PAN, no score pulls, no payments.
