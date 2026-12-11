# Marketplace phone redesign — Stage 0 audit (2026-12-11)

Plan: `MARKETPLACE_MOBILE_PROMPT.md`. No code changed in this stage.

## 1. What was checked

**9paisa today.** Vite dev server (current `byok` source, cc3aa58), Playwright Chromium in phone mode at 360 / 390 / 412
px (2x), full-page shots, plus desktop baselines at 1024 / 1440. All in `tests/e2e/baselines/marketplace-mobile-before/`
(47 PNGs + `facts.json`):

| Shots | Pages |
|---|---|
| `<page>-360/390/412.png` | home, product-personal-loan, product-home-loan, topic-msme-loan, calc-emi, calc-eligibility, calc-fd, credit-score, learn, bill-payments, not-found |
| `menu-open-<w>.png`, `footer-<w>.png` | ☰ panel open on Personal Loan; footer alone |
| `desktop-<page>-1024/1440.png` | home, product-personal-loan, calc-emi, footer — **the Stage 6 "unchanged above 760px" reference** |

Measured at 360: no sideways scroll on any page, one H1 everywhere, header 61px. The only console errors are 502s from
`/api/...` because the backend was not running (not a page fault).

**The reference site, live.** It could not be confirmed:
- Headless Chromium gets "Access Denied" (bot protection). That was not worked around.
- In the user's Chrome (Claude in Chrome) the window would not shrink: the page still reported 1536px, so only the
  desktop template could be read. Confirmed from it: footer `#0e0f20` (= our `--footer-bg`) with a `#1c1d2e` inner band;
  body font there is Open Sans on that older calculator template (the newer pages in the screenshots use Poppins).
- **So the user's 21 phone screenshots (re-sent 2026-12-11, 720px = 360 CSS px) are the spec.** Re-measured from them
  (screenshot px ÷ 2, ±2px); differences from the prompt are in bold:

| Item | Measured | Prompt said |
|---|---|---|
| Header height | **~51px** (☰ 44px target, Sign In outlined ~74×32, 8px radius) | ~56px → use 56 (our logo + 44px targets need it) |
| Menu level-1 row | 57px, icon ~22px, label ~17px, chevron right, divider inset 24px | ~56px ✓ |
| Menu drawer width | ~302px of 360 (**84%**), grey scroll thumb at the edge | ~85% ✓ |
| Level-2 icon rail | 60px wide, rows ~60px, active row white with 3px blue left bar | ✓ |
| Level-2 accordion head | ~17px label, blue + / −, light-blue divider | ✓ |
| Sticky tab bar | 52px, light blue band, active tab blue text + 3px underline, › / ‹ end buttons with a shadow | ✓ |
| Calculator result band | inset light-blue band inside the card, "View Breakdown" outlined pill ~124×26 | ✓ |
| Field row | grey label left, value right on an underline; field sits in a **light grey inner box, 8px radius** | new detail: inner grey box per field |
| Preset pills | ~38×26 (visual), 1px grey border; selected blue border + light-blue fill | ✓ (keep a 44px hit area) |
| Slider | track ~4px, thumb ~20px white with 3px blue ring; min/max 11px grey | **track ~4px**, not 6 |
| Check icon in lists | **~18px** filled blue circle, white tick; nested list indented ~42px | ~22px → use 18–20 |
| FAQ card | 12px radius, 1px `#dde3ec`, 12px gap, blue + right | ✓ |
| Home tile circle | ~67px, 1px border, grey inner fill; badge pill ~11px bold overlapping the bottom | ✓ |
| Calculator carousel card | ~286px (**80%**), tinted header, rows ~53px with chevrons, 3px progress bar | ~85% → 80% |
| Sticky bottom bar | rounded top ~16px, chevron tab centred on its top edge, ~100px tall | ✓ (ours: no person image, shorter) |
| Back-to-top | ~38px dark circle, white arrow, bottom right above the bar | **dark**, not blue |
| Footer | navy `#0e0f20`, columns scroll sideways with a thin progress bar; band `#1c1d2e` with 2 link columns | ✓ |

## 2. Token map (no near-duplicates added)

| Prompt look | Use | Note |
|---|---|---|
| Blue links / active / slider | `--accent` #0066ff, `--link` #005ce6 | as is |
| Page grey between cards `#f4f6fa` | `--surface` #f7f8fa | close enough; no new token |
| Tinted bands `#eef4fd` | `--accent-soft` #f2f7ff | as is |
| Card border `#dde3ec` | `--line` #e4e4e3 for plain, `--line-accent` #bfd9ff for selected | as is |
| Green badge pill, white text | **new `--mp-badge` #1a7f37** | `--ok` #0e471e is a dark *text* green; white on it is fine (13:1) but looks black-green. #1a7f37 gives white text 5.1:1 |
| Footer bottom band | **new `--footer-band` #1c1d2e** | does not exist yet; value confirmed live |
| Serif headings | `--font-display` (Roboto Serif) | already used: H1 30px/1.35, H2 20px at 360 |
| Body | `--font` Poppins 15px | `body` element is Inter, `.mp` sets Poppins: fine |
| Buttons | `.mp-button` radius **4px**, 44px tall | prompt wants 8px radius, 48px tall on phones |

Both new tokens are declared only inside `@media (max-width: 760px)` under `.mp`, so desktop cannot change.

## 3. Gaps, component by component (360px)

| # | Component | Today | Gap to the prompt |
|---|---|---|---|
| 1 | Header | brand left, Sign In, ☰ **right** (bordered box), 61px | ☰ moves left of the logo as three thin lines, no box; 56px |
| 2 | Menu | right-side panel, accordion of 5 groups, Personal Loan alone is ~25 rows long | left drawer, level 1 rows with icons, level 2 with icon rail + list + accordions. All behaviour (Escape, focus return, scroll lock, current page) is already in `MarketplaceMobileMenu.jsx` and is kept |
| 3 | Home | hero carousel (dark card), 2 tile rows on white, big "Get guidance" image card, search, 4 long product cards, calculator cards stacked, FAQ, footer: **~4,700px tall** | grey page with white tile cards (4-col round icons), banners full width, calculator cards side-scrolling; product cards become tiles, so the page gets much shorter |
| 4 | Product pages | very long (Personal Loan **~7,850px**): hero, calculator, filters + 6 sample lenders, tables, FAQ | sticky tab bar to jump; feature row; content check-lists |
| 5 | Topic pages | breadcrumb ok; anchor links ("Funding options", "Documents checklist", "FAQs") wrap as plain links | they become the sticky tab bar |
| 6 | Calculators | **real bugs**: label and value run together ("Loan amount₹5,00,000"), min/max glued ("₹5,000₹1,00,00,000"), slider only ~40% of the card wide | result band on top, label/value row, full-width thick slider, min/max under the ends, pills |
| 7 | Topic planner (MSME etc.) | plain number boxes, violet button | same calculator card look (no maths change) |
| 8 | Content lists | plain bullets | blue round check rows |
| 9 | FAQ | rows squeezed together on white, chevrons; on the EMI page two questions touch | one white card per question with +/− |
| 10 | Footer | 5 groups stacked in 2 columns, **~1,050px**; "Back to top" text link; popular-calculator chips | sideways columns or accordions (decision 4), `--footer-band` bottom band |
| 11 | Sticky bottom bar | dark "Planning a personal loan?" bar on product pages | rounded top, collapse handle, safe-area; round back-to-top |
| 12 | Touch targets | 35–63 elements under 44px per page (logo link, breadcrumb, ₹ pills, inline links) | pills/menu/tabs to ≥44px; inline text links in paragraphs are exempt (WCAG 2.5.8 inline exception) |

## 4. Risks

1. **Desktop must not move.** Every new rule goes inside `@media (max-width: 760px)` with a `.mp` prefix; Stage 6
   compares the desktop baselines pixel by pixel. JSX changes (tab bar, drawer, check icons) must render nothing new
   above 760px, or render hidden.
2. **Lazy page CSS order.** Page stylesheets load after `marketplaceMobile.css`; the `.mp` prefix (two classes) wins
   over their single classes, but some pages use two-class selectors already (e.g. `.pl-calc .x`). Check per page;
   use a third class rather than `!important`.
3. **Calculator maths untouched.** `calculators.js` stays as is; only markup/CSS of the sliders. `editableUnit` input
   behaviour is kept. The e2e test will type values and check the result.
4. **Dark mode.** `skin-pb.css` has dark tokens. The Marketplace on phones must look right in both; new colours go
   through tokens with dark values.
5. **Menu rewrite.** `tests/e2e/test_e2e_marketplace_account.py` uses `.mpm-toggle` and the panel's Sign Out; keep
   those class names/labels or update the test in the same stage.
6. **User edits in parallel** (`MarketplaceHome.jsx`, `MarketplaceFooter.jsx`, `Marketplace.jsx`, calculators). Stage
   only my hunks when asked to commit.
7. **Honesty.** Badges and the top strip carry no offers; sample lenders stay labelled.
8. **Size.** A sticky tab bar + sticky bottom bar + header eat vertical space on a 640px-tall phone: header 56 + tabs
   44 + bottom bar ~64 = 164px. The bottom bar collapse matters.

## 5. Decisions for the user

1. **Menu:** (a) left drawer with icon rail and level-2 screens, as in the prompt — *recommended*, today's single
   accordion is ~25 rows deep for Personal Loan alone; or (b) keep the right-side accordion and only restyle it.
2. **Home tile badges:** (a) a few honest labels — "Free tool" on calculators, "Guide" on credit/bill guides, "New"
   on the newest pages — *recommended, used sparingly (max 1–2 per card)*; or (b) none.
3. **Sticky tab bar on product/topic pages:** (a) yes, sections: EMI calculator · Compare examples · How it works ·
   Eligibility & documents · FAQs (topic pages: their existing anchor sections) — *recommended*; or (b) no.
4. **Footer on phones:** (a) stacked +/− accordions, one per column — *recommended*: shorter and easier to reach
   than sideways scrolling, which hides links off screen; or (b) sideways-scrolling columns as in the prompt.
5. **Top strip:** (a) none — *recommended*; or (b) "Try Loan Copilot free — Sign In" (true: the Free plan exists).
