# Marketplace on phones

The public 9paisa Marketplace was redesigned for phones (760px wide and below) in December 2026, following
`MARKETPLACE_MOBILE_PROMPT.md` and the audit in `MARKETPLACE_MOBILE_AUDIT.md`. The look follows the Paisabazaar
mobile style only: layout and interaction patterns. The name, wording, icons, images and offers are 9paisa's own, and
lenders stay labelled as sample data.

Tablets and desktops (above 760px) look exactly as before. Every new rule is either inside
`@media (max-width: 760px)` or a line that hides a phone-only control.

## What changed

| Area | On a phone now |
|---|---|
| Header | Sticky, 56px. ☰ on the left of the logo, Sign In / Sign Out on the right. |
| Menu | Drawer from the left. Level 1 lists 8 sections with icons. Tapping one opens level 2: ← back, an icon rail to switch sections, and +/− groups of links. It opens on the current page's section. Escape, the backdrop or a link closes it, and focus returns to ☰. |
| Home | Full-width swipeable banners. Product sections are white cards of round icon tiles, with honest badges ("Guide", "Free tool"). Calculators sit in a sideways row with a progress bar. |
| Loan product and topic pages | A sticky "On this page" tab bar under the header that follows the scroll (‹ › arrows at the ends). Also a feature row, check-mark lists, numbered steps, pill filters, and offer and rate cards. |
| Calculators (all 26) | One card style. Each field sits in a grey box with the label on the left and the value on the right. Sliders have a blue track and a white thumb, with min and max under the ends. Preset pills are at least 44px. The result is in a light blue band, and buttons are full-width blue. Small print is grey italic. |
| Credit score, bill and guide pages | Check-mark lists and numbered steps, card styling. |
| FAQs | One white card per question, with a blue + that turns into −. |
| Footer | Each link column is a +/− accordion, one open at a time. Below it is a lighter band with two columns of links, then the disclaimer. |
| Bottom bar (product pages) | Rounded top, with a handle that folds it away for the rest of the browser session (`sessionStorage` key `mp-bottom-bar`). |
| Back to top | A round dark button, bottom right, shown after one screen of scrolling. It sits under the header and the menu drawer. |
| Touch targets | Buttons, pills, standalone links, breadcrumbs and footer links are at least 44px tall. Links inside sentences keep their text size. |

Calculator maths, page text, routes, SEO and the Sign In / Sign Out behaviour did not change.

## Files

New:
- `frontend/src/marketplace/marketplaceMobileHome.css`: home.
- `frontend/src/marketplace/marketplaceMobilePages.css`: product and topic pages, tab bar.
- `frontend/src/marketplace/marketplaceMobileCalculators.css`: calculators.
- `frontend/src/marketplace/marketplaceMobileContent.css`: content pages, FAQs, 404, footer, bottom bar, back to top.
- `frontend/src/marketplace/calculatorSlider.css`: the slider's base styles on every screen size (moved out of
  `loanEligibility.css`).
- `frontend/src/marketplace/sectionTabs.jsx`: tab bar scroll-spy and arrows. It only acts at 760px and below.
- `tests/e2e/test_e2e_marketplace_mobile.py`: menu levels, tab bar, calculators, bottom bar, footer, back to top, desktop unchanged.

Changed:
- `marketplaceMobile.css`: rewritten. Phone tokens, header, drawer.
- `MarketplaceMobileMenu.jsx`: rewritten. The drawer.
- `Marketplace.jsx`: ☰ before the logo, menu quick links, the four new CSS imports.
- `MarketplaceHome.jsx`: tile badges, banner swipe, calculator progress bar.
- `LoanProductPage.jsx` and `LoanLanding.jsx`: tab bar wiring. The topic page gets a phone-only `.bl-tabs` nav, and the product page bottom bar gets its fold handle.
- `MarketplaceFooter.jsx`: phone-only accordion buttons, a `display: contents` link wrapper, and the back-to-top button.

Phone CSS rules all start with `.mp`, so the lazily loaded page CSS cannot override them.

## Things to know before editing

- **Do not add a `::-webkit-scrollbar` rule or a `data:` image URL to any Marketplace CSS, even inside the phone
  query.** Either one changes how desktop text is anti-aliased (measured at 1024px). Hide scrollbars with
  `scrollbar-width: none` and draw small icons with borders.
- A row of pills that must not wrap, inside a grid, needs `minmax(0, 1fr)` columns and `min-width: 0`. Otherwise it
  widens the page.
- To check for sideways scrolling in phone emulation, check that `innerWidth` equals the viewport width. Emulation
  widens `innerWidth` when content overflows, so `scrollWidth > innerWidth` misses it.
- Even unchanged, the desktop pages sometimes render text in one of two slightly different ways. Compare screenshots
  with a fresh browser tab per page, and repeat any page that differs before treating it as a change.
- Fixed after the redesign (December 2026; it changes desktop): the slider styles now live in `calculatorSlider.css`,
  which `CalculatorSlider.jsx` loads itself. Before, they were only in `loanEligibility.css`, so on the loan EMI,
  Fixed Deposit and SIP pages the label and value ran together and the slider was short.
- Fixed after the redesign (December 2026; it changes desktop): the green "Strong" label on the Credit Score bands is
  now `#1a7f37` (4.5:1 or better on white). The band's top border keeps `#1d8a4e`.
- On phones, the FAQ +/− is drawn with `summary::before`, and the desktop chevron (`::after`) is only hidden. Do not
  change the chevron's `transform` in a phone rule. It has a transition, so the chevron would visibly rotate whenever
  the window crosses 760px wide, and that would also break screenshot comparisons.

## Screenshots

- Before: `tests/e2e/baselines/marketplace-mobile-before/`. Phones at 360, 390 and 412px, the open menu, the footer,
  and the desktop references at 1024 and 1440px, plus `facts.json`.
- After: `tests/e2e/baselines/marketplace-mobile-after/`. The same set, taken the same way.

## How to roll back

All of it: revert the commit that added this file.

Part of it: do not just delete a CSS import. Each phone CSS file also holds the lines that hide its phone-only
buttons on desktop, so removing an import would show those buttons on desktop. Revert the matching JSX change
together with the import:

| Area | Remove the import of | Also revert in |
|---|---|---|
| Home | `marketplaceMobileHome.css` | `MarketplaceHome.jsx` |
| Product and topic pages | `marketplaceMobilePages.css` | `LoanProductPage.jsx`, `LoanLanding.jsx` (tab bar) |
| Calculators | `marketplaceMobileCalculators.css` | nothing |
| Content, footer, bottom bar | `marketplaceMobileContent.css` | `MarketplaceFooter.jsx`, `LoanProductPage.jsx` (fold handle) |

## Tests

```
venv/Scripts/python.exe -m pytest -q tests/test_marketplace_seo.py tests/e2e/test_e2e_marketplace_account.py tests/e2e/test_e2e_marketplace_mobile.py
```

The e2e tests use the built app, so run `npm run build` in `frontend/` first.
