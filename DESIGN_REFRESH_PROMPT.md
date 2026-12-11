# Redesign 9paisa in the Paisabazaar Visual Style (all screens except New Chat and Document Chat)

(Prompt as given by the user on 2026-12-11. Stage 0 output goes in DESIGN_REFRESH_AUDIT.md.)

## Objective

Give every 9paisa screen except **New Chat** and **Document Chat** the look of the Paisabazaar website
(www.paisabazaar.com): its colour combination, font family, font weights and sizes, buttons, cards, inputs,
spacing and overall feel.

New Chat and Document Chat must look exactly as they do today, down to the pixel.

This is a visual change only. No API, route, permission, feature switch, text, translation or behaviour changes.

## What "like Paisabazaar" means, and what it does not

Copy the **style**:
- colour palette (primary, secondary/accent, CTA, links, backgrounds, borders, text shades, success/warning/error)
- font family, weights, sizes, line heights, letter spacing
- button shape, padding, radius, shadow, hover and pressed states
- card, tile and panel style (radius, border, shadow, background)
- input, select, checkbox and tab styles
- header/top-bar treatment, section spacing, content width, table style

Do **not** copy:
- the Paisabazaar logo, name, wordmark or favicon
- their images, illustrations, icons, banners or photos
- their marketing text or page layouts one-for-one

The product stays **9PAISA**: our logo, our name, our text. Nobody should mistake a 9paisa page for a
Paisabazaar page. If a value is a registered brand asset (for example a custom licensed font), use the closest free
equivalent instead.

## Scope

### In scope (new look)
Every screen and component that is not New Chat or Document Chat, including:
- Login / sign-up (`AuthScreen.jsx`) and Banking Partner registration (`BankerRegistration.jsx`, `BankerReview.jsx`)
- Home dashboard (`Dashboard.jsx`) and Banking Partner portal (`BankerPortal.jsx`)
- Tools (`ToolsPage.jsx`), Billing (`BillingPage.jsx`, `Usage.jsx`), API keys (`ApiKeys.jsx`)
- Help & Support (`SupportPage.jsx`, `SupportThread.jsx`, `SupportDesk.jsx`, `support.css`)
- The whole Admin console (`AdminConsole.jsx`, `admin-console.css` and every admin tab component:
  Knowledge, Knowledge Gaps, Lender Rules, Lender Lists, Institutions, Report Patterns, Templates, Tools admin,
  Voice admin, New Chat admin, Doc Chat admin, Answer quality, RAG quality, Billing admin, Ads, AI rules/playground,
  Data quality, Document verification, Support inbox)
- Dialogs that open from these screens (password dialog, confirmations), splash screen, offline page
  (`public/offline.html`), loading states, empty states, toasts

### Out of scope (must not change at all)
- **New Chat**: `ChatView.jsx`, `Composer.jsx`, `ResultView.jsx`, `ScreeningView.jsx`, `CaseForm.jsx`,
  `CaseSheet.jsx`, `ChecklistPanel.jsx`, `NextActionCard.jsx`, voice controls inside the chat, and the answer
  rendering (`Markdown.jsx`, `.md` styles) as it appears in New Chat
- **Document Chat**: `DocumentChat.jsx`, `document-chat.css`, its Files panel, chips and answer reports
- Answer PDFs downloaded from either chat

### Decide in Stage 0 (bring to the user)
1. **Sidebar.** It is shown on every page, including New Chat and Document Chat. Recommended: the sidebar gets the
   new look everywhere (it is app navigation, not chat design). Alternative: it keeps today's look everywhere.
   Do not let it change look as the user moves between pages.
2. **Logo colours.** Today's brand gradient (purple to magenta, `--brand`) matches the 9PAISA logo. Paisabazaar's
   primary colour will not. Recommended: buttons and accents follow the Paisabazaar palette, the logo itself is
   unchanged. Ask the user.
3. **Dark mode.** Paisabazaar has no dark theme; 9paisa has Light / Dark / System. Recommended: build a dark version
   of the new palette with the same hues, darker surfaces and AA contrast.
4. **Shared answer box.** If `.md` answer styling appears on an in-scope page (for example Knowledge Base previews or
   Support), confirm whether it keeps the chat look or takes the new look there.

## Paisabazaar design tokens (read from the live site in Chrome, 2026-12-11)

Computed styles from www.paisabazaar.com (home) and /personal-loan/, desktop 1536px wide. Counts are how many
visible elements used the value.

### Fonts
| Use | Value |
|---|---|
| Body and UI (almost everything) | **Poppins** 400 / 500 / 600 / 700 (Google Fonts), fallback `system-ui, -apple-system, "Segoe UI", Arial, sans-serif` |
| Hero and section headings | **Roboto Serif** (variable 100–900, Google Fonts), fallback `Georgia, "Times New Roman", serif` |
| Body text | 14px / 400, line height 21px (1.5) |
| Hero h1 | 38px, line 1 at 400, line 2 at 700, line height ~1.5, colour #45484d (serif) |
| Section headings | 24px / 600–700 (serif) |
| Card/section titles (h2, h3) | 18px / 500–600, line height 27px, colour #1c1d1f (Poppins) |
| Common small sizes | 16px/600 and 16px/500 (buttons, titles), 14px/500–600 (labels), 12px/500 (badges, captions), 10px/400–600 (tiny tags) |
| Nav links | 14px / 400, #373a3e |

### Colours
| Role | Value |
|---|---|
| Primary (links, outline buttons, Apply Now, active borders) | **#0066ff** |
| Primary tint backgrounds | #f2f7ff, `#0066ff` at 5–6% opacity, #e6e9ff |
| Primary-tinted borders | #bfd9ff, #d9e8ff, `#0066ff` at 10% (table lines) |
| Hero CTA (personal loan page) | **#7a1cff** violet, white text |
| Dark CTA ("Know More") | #1c1d1f, white text |
| Heading text | #1c1d1f (also #030712 on product pages) |
| Body text | #373a3e |
| Secondary text | #6a6d71, #8f9194 |
| Faint text / placeholders | #9f9fa6, #b5b6b8 |
| Page and card background | #ffffff; light greys #f6f6f6, #f7f8fa |
| Hairline borders | #e4e4e3 (most common), #e5e7eb |
| Success badge | text #0e471e on gradient `linear-gradient(90deg,#c8ecd2,#def3e4)`; soft bg #f4fbf6 |
| Warm accent | #f2a24d at 20% opacity (badge background) |
| Soft violet accent | #f9f2ff, #f9e3ff |
| Footer | background #0e0f20, text #ffffff |
| Hero panel gradient | `linear-gradient(125deg,#f2f7ff -11.86%,#ffffff 32.88%)` |

### Shapes, shadows, layout
| Element | Value |
|---|---|
| Radius | 8px is the standard (cards, tiles, primary buttons); 4px on outline/blue buttons; 12px and 16px on large cards; 100px pills for dark CTAs; 50% round icon tiles |
| Card | white, radius 8px, padding 16px, shadow `0 0 8px rgba(0,0,0,.08)`; large card radius 16px, border 0.8px #d9e8ff, shadow `0 0 8px rgba(0,0,0,.12)` |
| Card shadow (home tiles) | `0 2px 10px rgba(52,105,203,.12)` (blue-tinted) |
| Raised card shadow | `0 2px 4px rgba(5,47,95,.04), 0 12px 16px rgba(52,105,203,.12)` |
| Filled button | #0066ff, white, radius 4px, padding 8px 16px, height 48px, 14px/500 |
| Hero button | #7a1cff, white, radius 8px, padding 8px 16px, height 48px, 16px/500, with a right arrow |
| Outline button ("Sign In", "READ MORE") | white bg, #0066ff text, 0.8px #0066ff border, radius 4px, padding 6px 18px (height 34px) or 10px 24px (height 40px) |
| Pill button ("Know More") | #1c1d1f bg, white, radius 100px, padding 10px 24px, height 44px, 16px/600 |
| Tables | header 14px/500 #1f1f1f, cells 14px #1c1d1f, padding 12px, row lines `#0066ff` at 10% |
| Header | white, 116px tall incl. utility bar, bottom border 0.8px #e4e4e3, no shadow; outline Sign In at the right |
| Content width | `.container` max-width 1200px, centred |

Notes for the build:
- Inputs on their forms are borderless inside styled wrappers, so input styling was not captured reliably. Build
  inputs from the card rules: white, 1px #e4e4e3 border, radius 8px, height 48px, focus border #0066ff.
- The 9PAISA logo is purple/magenta and Paisabazaar's hero CTA is violet #7a1cff, so decision 2 below has an easy
  middle way: #0066ff for normal actions, #7a1cff for the one main call to action on a page.
- Poppins has no Devanagari. Keep `Noto Sans Devanagari` right after Poppins in the stack.
- Re-check any value in a browser before using it if more than a few weeks have passed; the site may change.

## How the styling works today (facts from the repo, 2026-12-11)

- `frontend/src/styles.css` (about 1,650 lines) defines all colours as CSS variables on `:root`: `--bg`,
  `--bg-side`, `--surface`, `--surface-2`, `--hover`, `--line`, `--text`, `--muted`, `--faint`, `--accent`,
  `--accent-hover`, `--accent-soft`, `--accent-ink`, `--brand`, `--brand-hover`, `--send`, `--danger`, `--warn`,
  `--info` (plus `-soft` variants), `--shadow`, `--menu-shadow`, `--r` (radius 12px), `--font`.
- Dark mode is set three ways and all three must be kept in step: `@media (prefers-color-scheme:dark)` on
  `:root:not([data-theme="light"])`, `:root[data-theme="dark"]`, and `theme.js`, which sets `<html data-theme>`.
- The font is Inter + Noto Sans Devanagari, loaded from Google Fonts in `frontend/index.html`.
- Some colours are hard-coded rather than variables (for example the green "done" tones `#5cc99a`/`#1f3a2e`,
  the Tools chart series `#338ced`/`#e76624`) in `styles.css`, `admin-console.css` and `support.css`. JSX files may
  also contain inline colours.
- `App.jsx` chooses the page from `route.page` inside `<div className="main-slot">`. New Chat is the default branch
  (`ChatView`); Document Chat is `route.page === "docs"`.

Because New Chat and Document Chat read the same `:root` variables, **changing the `:root` values would change
those two screens too.** This is the main risk of the whole task.

## Required approach: a scoped skin

1. Leave the existing `:root` values (light and dark) exactly as they are. They remain the chat look.
2. Add a new token set under one scope, for example `[data-skin="pb"]`, in a new file
   `frontend/src/skin-pb.css`, with light values and dark values written the same three ways as today.
3. In `App.jsx`, set `data-skin="pb"` on `.main-slot` when the page is **not** New Chat and **not** Document Chat.
   Set it on the auth and banker-registration screens as well. If decision 1 says the sidebar takes the new look,
   set it on the sidebar too.
4. Component styles for in-scope screens use only variables. Replace every hard-coded colour in in-scope CSS and
   JSX with a token.
5. If a shared class (`.btn`, `.card`, inputs, tabs) needs a different shape for the new look (radius, padding,
   weight), write the override as `[data-skin="pb"] .btn { ... }`, never by editing the base rule the chat uses.
6. Fonts: add the Paisabazaar font family (or its closest free equivalent) to `index.html`, with
   `display=swap`. Set `--font` only inside the skin scope. Keep `Noto Sans Devanagari` in the stack so Hindi and
   Marathi still render correctly.
7. Add a switch so it can be turned off in production without a deploy, following the project's existing
   feature-switch pattern (for example `DESIGN_SKIN=off|admins|on`, sent to the browser with `/api/auth/me`).
   Default **off**. When off, no `data-skin` attribute is set and the app looks exactly as it does today.

## Stages

Commit after each stage. Do not deploy. Do not run the golden tests (they are not needed for a visual change and
need the user's permission anyway).

### Stage 0: Map the tokens and audit (no code changes)
- Start from the token tables above (captured 2026-12-11). Paisabazaar refuses automated fetches (HTTP 403), so if
  a value needs re-checking, read the computed style in Chrome (Claude in Chrome tools) rather than fetching.
  Fill the gaps the tables leave: tabs, checkboxes, dropdowns, toasts, focus states.
- In DESIGN_REFRESH_AUDIT.md, map every existing 9paisa variable (`--bg`, `--accent`, `--line`, ...) to its new
  value: name, Paisabazaar value, where it was seen, proposed 9paisa token. Mark anything inferred as inferred.
- Check each colour pair for WCAG AA contrast (4.5:1 body text, 3:1 large text and UI). Where Paisabazaar fails,
  adjust and note it.
- Propose the dark-mode counterpart of each token.
- List every in-scope file with hard-coded colours, and every shared class the chat screens also use.
- Take "before" screenshots of New Chat and Document Chat (light and dark, desktop 1440px and mobile 390px). These are
  the reference for Stage 5.
- Bring the four decisions above to the user. Wait for answers before Stage 1.

### Stage 1: Skin foundation
- `skin-pb.css` with the token set (light + dark, all three dark-mode forms), font loading in `index.html`,
  `data-skin` wiring in `App.jsx`, the `DESIGN_SKIN` switch. With the switch on, the in-scope pages already pick up
  the new colours through the variables.

### Stage 2: Shared controls
- Buttons (primary, ghost, danger, small, block), icon buttons, links, inputs, selects, checkboxes, radios, tabs,
  badges, counts, tables, dialogs, toasts, empty and loading states, all scoped under `[data-skin="pb"]`.

### Stage 3: User-facing screens
- Login/sign-up, account-type picker, Banking Partner registration, Home dashboard, Banking Partner portal, Tools,
  Billing/Usage, API keys, Help & Support, splash, offline page, sidebar (per decision 1).
- Charts (Tools, Dashboard, Billing): series colours from the new palette, checked in light and dark.

### Stage 4: Admin console
- Every admin tab and its CSS. Replace hard-coded colours, align tables, filters, cards and forms to the new look.

### Stage 5: Verification
- **Chat unchanged:** take "after" screenshots of New Chat and Document Chat at the same sizes and themes as Stage 0
  with the switch **on**. They must match the "before" screenshots exactly. Add a Playwright check in `tests/e2e`
  that compares them, so later changes cannot break this.
- **Switch off = today:** with `DESIGN_SKIN=off`, every page looks exactly as before.
- **Every in-scope page** in light, dark and System, at 1440px, 768px and 390px: no unreadable text, no leftover
  purple/magenta accents where the new palette should be, no layout breaks, touch targets still at least 44px.
- Hindi and Marathi pages still render in Devanagari with the new font stack.
- Keyboard focus outlines are visible in both themes.
- Run the existing non-golden tests (unit, integration, system, e2e) and report the results.
- Write `DESIGN_REFRESH.md`: what changed, the token table, how to switch it on for admins first and then everyone,
  and how to switch it off.

## Rules

- Visual only. Do not rename classes the chat screens use; add skin-scoped overrides instead.
- Do not touch `document-chat.css`, `ChatView.jsx`, `Composer.jsx`, `ResultView.jsx` or the other out-of-scope files
  unless a change there is needed only to keep them from picking up the skin, and say so if it is.
- No new UI framework or CSS library. Plain CSS with variables, as today.
- Keep the 9PAISA logo, name, favicon and app icons.
- Do not deploy. Report each stage's result and what is left.
