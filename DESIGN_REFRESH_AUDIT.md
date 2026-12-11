# Design refresh: Stage 0 audit (2026-12-11)

Stage 0 of DESIGN_REFRESH_PROMPT.md. No app code was changed. Outputs: this file, the reference screenshots in
`tests/e2e/baselines/chat-look/`, and the script that takes them, `tests/e2e/capture_chat_look.py`.

Paisabazaar's measured values are in the prompt ("Paisabazaar design tokens", read in Chrome on 2026-12-11). This file
maps them onto 9paisa's variables, checks contrast, and lists what Stage 1-4 must touch.

## 1. How the code is laid out for this

| Fact | Consequence |
|---|---|
| All colours are CSS variables on `:root` in `styles.css` (light, plus dark written two ways: `@media (prefers-color-scheme:dark)` and `[data-theme="dark"]`). | The skin overrides the same variable names under `[data-skin="pb"]`, written the same three ways. |
| `App.jsx` renders every page inside `<div className="main-slot">`, which is `display:contents` (`styles.css:121`). | Custom properties still inherit through a `display:contents` element, so `data-skin` on `.main-slot` works. |
| No `createPortal` or `document.body.append` anywhere in `frontend/src`. | Dialogs and menus stay inside the subtree that has the skin. |
| The sidebar (`nav.sidebar`) and `PasswordDialog` are rendered in `.app`, **outside** `.main-slot`. | They follow decision 1: skin them by putting `data-skin` on them too, or not at all. |
| The Admin console already has its own scoped tokens on `.console` (`--canvas`, `--card`, `--card-line`, `--head-bg`, `--row-hover`, `--ink-2`, `--ink-3`), `admin-console.css:3-17`. | Stage 4 re-points these to the skin values rather than writing new rules. |
| Help & Support has its own WhatsApp-style palette (`--wa-*`) on `.sup-page, .sup-admin-wrap`, `support.css:6-27`. | See decision 5. |
| The Tools calculator has a blue palette of its own on mobile (`light-dark(...)` in `.calc-area`, `styles.css:1471-1485`) and chart series `--series-1/2` on `.tools-page` (`styles.css:1386-1388`). | Stage 3 replaces both with skin tokens. |
| Fonts: Inter + Noto Sans Devanagari from Google Fonts (`index.html:21`). | Add Poppins (400/500/600/700) and Roboto Serif (400, 600, 700) to the same link. Inter stays: the chats use it. |

## 2. Token map

Light values come from the measured Paisabazaar values. Dark values are **inferred** (Paisabazaar has no dark theme):
the same hues on the near-black navy of its footer (#0e0f20). "Today" is the current 9paisa light value.

| 9paisa variable | Today (light) | Skin light | Skin dark (inferred) | Source / note |
|---|---|---|---|---|
| `--font` | Inter, Noto Sans Devanagari, … | `"Poppins","Noto Sans Devanagari",system-ui,-apple-system,"Segoe UI",Arial,sans-serif` | same | measured; Devanagari kept second |
| `--font-display` (new) | – | `"Roboto Serif","Noto Sans Devanagari",Georgia,serif` | same | measured; page titles only |
| `--bg` | #ffffff | #ffffff | #0e0f20 | measured / footer colour |
| `--bg-side` | #f9f9f9 | #f7f8fa | #0a0b18 | measured #f7f8fa |
| `--surface` | #f4f4f4 | #f7f8fa | #171a2e | measured |
| `--surface-2` | #ffffff | #ffffff | #14162a | measured |
| `--hover` | #ececec | #f2f7ff | #1c2140 | measured blue tint |
| `--line` | #e3e3e3 | #e4e4e3 | #2a2d45 | measured (decorative lines only) |
| `--input-line` (new) | – | #8f9194 | #5a5f7a | form-field borders need 3:1 (see §3) |
| `--text` | #0d0d0d | #1c1d1f | #eef0f6 | measured heading colour |
| `--text-body` (new) | – | #373a3e | #d6d9e3 | measured body colour |
| `--muted` | #5d5d5d | #6a6d71 | #a9adbd | measured |
| `--faint` | #8f8f8f | #707377 | #8a8fa3 | adjusted: measured #8f9194 / #9f9fa6 fail 4.5:1 |
| `--accent` | #5b45e0 | #0066ff | #5c9dff | measured; fills, borders, focus ring |
| `--link` (new) | – | #005ce6 | #5c9dff | adjusted: #0066ff on #f2f7ff is 4.49:1 |
| `--accent-hover` | #4a35c9 | #0052cc | #70a9ff | inferred |
| `--accent-soft` | #efecfe | #f2f7ff | #14274d | measured |
| `--accent-ink` | #ffffff | #ffffff | #04122e | text on `--accent` |
| `--brand` (filled buttons) | purple→magenta gradient | #0066ff | #0f62f0 | measured; decision 2 |
| `--brand-hover` | gradient | #0052cc | #0a56d6 | inferred |
| `--cta` (new) | – | #7a1cff | #8f45ff | measured hero button; decision 2 |
| `--cta-hover` (new) | – | #6610e0 | #7a2cf0 | inferred |
| `--ok` / `--ok-soft` (new) | #1f8a5b / #e4f5ec (local) | #0e471e / #def3e4 | #7fd9a0 / #12301f | measured badge |
| `--danger` / `-soft` | #c4352b / #fbe9e7 | unchanged | unchanged (#f07167) | not seen on Paisabazaar |
| `--warn` / `-soft` | #8a6212 / #fbf3df | unchanged | unchanged | not seen |
| `--info` / `-soft` | #2b5b84 / #e4edf6 | #005ce6 / #f2f7ff | #5c9dff / #14274d | follows primary |
| `--shadow` | grey 2-layer | `0 2px 10px rgba(52,105,203,.12)` | `0 2px 10px rgba(0,0,0,.45)` | measured tile shadow |
| `--menu-shadow` | grey | `0 2px 4px rgba(5,47,95,.04),0 12px 16px rgba(52,105,203,.12)` | `0 12px 24px rgba(0,0,0,.55)` | measured raised card |
| `--r` | 12px | 8px | 8px | measured standard radius |
| `--footer-bg` (new) | – | #0e0f20 | #07080f | measured |
| `--series-1` / `--series-2` | #257de0 / #f47230 | #0066ff / #c56a12 | #5c9dff / #f2a24d | orange adjusted for 3:1 on white |

Admin console mapping (Stage 4): `--canvas` → #f7f8fa / #0a0b18, `--card` → #ffffff / #14162a,
`--card-line` → #e4e4e3 / #2a2d45, `--head-bg` → #f7f8fa / #171a2e, `--row-hover` → #f2f7ff / #1c2140,
`--ink-2` → #373a3e / #d6d9e3, `--ink-3` → #6a6d71 / #a9adbd, `--card-shadow` → the skin `--shadow`.

Shapes (Stage 2, measured): buttons 48px tall on forms, 40px in toolbars (today 40/34); filled radius 4px, the
`--cta` button radius 8px; cards radius 8px, padding 16px; large panels 16px with a 1px #d9e8ff border; outline
button = white, `--accent` text and 1px border; content max-width 1200px; table cells padding 12px with
`rgba(0,102,255,.1)` row lines.

## 3. Contrast (WCAG AA)

Measured with the WCAG 2 relative-luminance formula. Text needs 4.5:1, large text and UI parts 3:1.

| Pair | Ratio | Result |
|---|---|---|
| heading #1c1d1f on #fff | 16.87 | pass |
| body #373a3e on #fff | 11.43 | pass |
| muted #6a6d71 on #fff / on #f7f8fa | 5.20 / 4.89 | pass |
| Paisabazaar faint #8f9194 / #9f9fa6 on #fff | 3.16 / 2.63 | **fail**: used only for non-text; text uses #707377 (4.76) |
| #0066ff on #fff | 4.83 | pass |
| #0066ff on #f2f7ff | 4.49 | **fail** by a hair: links use #005ce6 (5.31 on #f2f7ff, 5.72 on #fff) |
| white on #0066ff / #0052cc | 4.83 / 6.82 | pass |
| white on #7a1cff | 6.11 | pass |
| success #0e471e on #def3e4 | 9.31 | pass |
| hairline #e4e4e3 on #fff | 1.27 | decorative only; input borders use #8f9194 (3.16) |
| chart orange #f2a24d on #fff | 2.09 | **fail**: light chart uses #c56a12 (3.86) |
| dark: text #eef0f6 on #0e0f20 / #171a2e | 16.64 / 15.06 | pass |
| dark: muted #a9adbd / faint #8a8fa3 on #171a2e | 7.68 / 5.34 | pass |
| dark: link #5c9dff on #171a2e | 6.31 | pass |
| dark: white on #0f62f0 / #8f45ff | 5.22 / 4.71 | pass (#1f6fff was 4.40, rejected) |
| dark: input border #5a5f7a on #0e0f20 | 3.03 | pass |

## 4. What each later stage touches

### Hard-coded colours in in-scope code

| File | Where | What |
|---|---|---|
| `styles.css` | 58, 65, 70 | `#fff` on logo/buttons (fine as is: white text on filled buttons) |
| `styles.css` | 137, 165, 846, 857, 868, 1081 | shadows and scrims (monitoring notice, answer-quality scrim, dialogs, sheets, sidebar scrim, drawer); keep, or use `--menu-shadow` |
| `styles.css` | 277-279 | Support card "done" green → `--ok` |
| `styles.css` | 291-333 | Knowledge Gaps admin (`.kb-gap-help`, `.kg-*`) uses `var(--x, #fallback)`; fallbacks fine, map `--ok/--warn/--bad` |
| `styles.css` | 714, 716 | `.primary` / `.danger` admin buttons (white text) |
| `styles.css` | 1335-1337 | Places map overlay and pins (shared with New Chat: leave) |
| `styles.css` | 1386-1388, 1442, 1471-1485 | Tools charts, calculator nav shadow, mobile calculator palette |
| `admin-console.css` | 4-16, 137, 157, 161, 263 | console tokens, ghost-button shadow, picker scrim, published chip |
| `support.css` | 6-27 and ~60 uses | WhatsApp palette: decision 5 |
| `ToolsPage.jsx:670`, `BillingPage.jsx:280` | Razorpay checkout `theme: { color: "#5b45e0" }` | read the skin's `--brand` at runtime |
| `index.html:11` | `<meta name="theme-color" content="#5b45e0">` | the phone's browser-bar colour on **every** page, chats included: leave unchanged |
| `public/offline.html` | 11 colours, standalone page | restyle with the skin values (no shared CSS there) |

Out of scope and **not** to be touched: `styles.css` sections "thread" (220-646), "recommendation" (647-681, 1200-1267),
"grounded answers" (949-978), "images in chat" (1268-1296), and `document-chat.css`.

### Components used on both chat and non-chat pages
- `Markdown.jsx` (`.md` answer styling) appears outside the chats in: AI Playground, Answer quality, Knowledge admin,
  RAG quality, Report patterns, Support thread, Tools. Decision 4.
- `Usage.jsx` (Sidebar, Dashboard, Banker portal, API keys, Answer quality, Billing admin, ChatView),
  `SupportNote.jsx` and `VerificationStatus.jsx` (both chats and admin), `Icon.jsx`. They follow the page they sit on
  through the variables; no per-component work.

## 5. Reference screenshots (New Chat and Document Chat, before)

`tests/e2e/baselines/chat-look/`: 12 PNGs = {New Chat empty, New Chat with an answer, Document Chat empty} ×
{light, dark} × {desktop 1440×900, mobile 390×844}. Taken from the real server with the fake model
(`venv/Scripts/python.exe tests/e2e/capture_chat_look.py`, after `npm run build`). The sidebar is painted over in
magenta, because it shows a random e-mail each run and its look is decision 1.

Repeatability: two consecutive runs are identical except up to 11 pixels per image with a channel difference of
at most 2/255 (font anti-aliasing on the answer screens). Stage 5 compares with a tolerance of
"no channel differs by more than 8", which catches any real colour change.

## 6. Decisions for the user

| # | Question | Recommendation |
|---|---|---|
| 1 | Sidebar: new look everywhere, or today's look everywhere? (It is shown on New Chat and Document Chat too.) | New look everywhere. It is app navigation; `PasswordDialog` follows it. |
| 2 | Buttons: Paisabazaar blue, or keep the 9PAISA purple→magenta gradient? | Blue #0066ff for ordinary filled buttons; violet #7a1cff (`--cta`) for the single main action on a page (Sign in, Apply/Pay, Save plan). Logo unchanged. |
| 3 | Dark mode for the new look? | Yes, with the inferred dark values in §2. |
| 4 | Answer boxes (`.md`) on non-chat pages (Tools, Support, admin previews): chat look or new look? | New look on those pages, so each page is consistent. The chats are not affected either way. |
| 5 | Help & Support's WhatsApp-style chat (green bubbles, wallpaper): keep it or restyle? | Keep the conversation pane as it is (people know it); restyle the page around it (header, list, buttons, empty state) with the skin. |

### Answers (user, 2026-12-11)
1. Sidebar: **new look everywhere** (with `PasswordDialog`).
2. Buttons: **blue #0066ff for ordinary filled buttons, violet #7a1cff for the one main action per page**; logo unchanged.
3. Dark mode: not asked separately; building it with the §2 dark values per the recommendation. Say so if that is wrong.
4. Answer boxes on non-chat pages: **new look**.
5. Help & Support: **keep the WhatsApp-style conversation pane**; restyle the page around it.

## 7. Stage 1 notes (2026-12-11)

- Switch: `DESIGN_SKIN=off|admin|on` (`app/services/design_skin.py`), sent as `design_skin` in `/api/auth/me` (this
  account) and `/api/auth/config` (the sign-in page: `on` only, since no account is known there).
- Where `data-skin="pb"` is set (`App.jsx`, `AuthScreen.jsx`): `.main-slot` unless the page actually shown is
  `ChatView` or `DocumentChat` (decided from the rendered element, so a route that falls back to a new chat is never
  skinned); a `.skin-slot` wrapper (`display:contents`) around the sidebar and around the password dialog; the
  sign-in and Banking Partner registration `<main className="auth">`.
- Fonts: **changed from the prompt.** Poppins and Roboto Serif are not added to `index.html`; `skin.js` adds the
  Google Fonts link only when the switch is on, so with it off the app fetches exactly what it did before.
- With the switch on, only the variables change so far (colours, `--r`, font family). Shapes, sizes and the
  hard-coded colours in §4 come in Stages 2-4; the Admin console keeps its own `.console` tokens until Stage 4.
- Checks: with the switch on, all 12 chat shots match the baselines (`compare_chat_look.py`, tolerance 8/255), and
  with it off as well. The capture script now waits for the thread's smooth scroll to stop: a shot taken mid-scroll
  put the answer on another sub-pixel offset (max 97/255 difference over the whole answer, no visible change).

## 8. Stage 2 notes (2026-12-11)

- `skin-pb.css` "Stage 2" block: headings, buttons (4px filled, blue outline ghost, new `.btn-cta` violet main action
  for Stage 3 to place), links, counts, tags, chips, form fields, tabs, panels, menus, tables, dialogs and the confirm
  bar. Scope base: 14px Poppins, line height 1.5, body text `--text-body`. New tokens `--line-accent`,
  `--table-line`, `--backdrop`.
- Form fields: one rule sets only the **border colour** (`--input-line`, 3:1) on every field except checkboxes,
  radios, ranges, files and colour pickers, so fields drawn without a border stay borderless. Help & Support's
  conversation area (`.sup-page`, `.sup-admin-wrap`) is excluded from the field and tab rules until Stage 3.
- The Admin console's own `.console` rules (loaded later, same specificity) still win inside the console, e.g. the
  grey ghost buttons: Stage 4.
- Reference shots re-taken: Chromium drew a few scattered glyphs differently from one launch to the next (up to 785
  pixels in one shot, single letters, even with software rendering), and the thread's smooth scroll could stop on a
  fractional offset. `capture_chat_look.py` now renders without the GPU and with fixed text smoothing, and jumps
  scrolled areas to their end; `compare_chat_look.py` allows 0.25% of a shot's pixels. The new baselines were taken
  with the switch off (Stage 1 showed the off state equals the Stage 0 pictures); three further runs (on, off, on)
  all match them.

## 9. Stage 3 notes (2026-12-11)

- Patterns from Paisabazaar's home page (the user's screenshot): serif hero headings (Roboto Serif) on a light-blue
  wash, icon tiles in round soft-shadowed badges, cards with 12-16px corners and the blue-tinted shadow.
- Pages: page frame (white top bar with a hairline, 1200px column), sidebar (open page = blue with a left bar),
  sign-in / sign-up / Banking Partner registration (white card on a blue wash, serif heading), Home (hero band,
  round-badge tiles, the first tile = main action on a blue wash), Tools (tool tiles, serif group headings, chart
  series `--pb-series-1/2` re-pointed on `.tools-page` and `.calc-area`), Billing (plan cards, serif plan name),
  Help & Support (list, filters, empty state and new-conversation form re-point the `--wa-*` variables; the
  conversation `.sup-thread` keeps its WhatsApp look and is the only part the Stage 2 field rule now skips).
- `.btn-cta` (violet, decision 2) added in the JSX to each page's one main action: sign-in Continue; each Banking
  Partner registration step's Continue / Submit; Start a conversation and Send to support; Upgrade plan; the
  Tools' Calculate / Check / CIBIL steps / Pay; the Banking Partner portal's Send a newer policy. With the switch off
  the class has no rules, so nothing changes.
- Razorpay checkout colour: `checkoutColor()` (skin.js) reads `--brand` from the skinned page; today's purple
  otherwise.
- Not changed, on purpose: `public/offline.html` (a static page shown by the service worker on every page, chats
  included, so it cannot follow the switch) and the splash logo (shown before the switch is known). The mobile
  calculator keeps its own blue palette (already close to the new one); only its chart colours follow the skin.
- Checks: light, dark and 390px mobile screenshots of sign-in, Home, Tools (list and EMI), Billing, Help & Support
  (list and new conversation); all 12 chat reference shots still match with the switch on; E2E asserts the violet
  main action and the 4px outline buttons.

## 10. Stage 4 notes (2026-12-11)

- Admin console (`admin-console.css`, lazy-loaded after `skin-pb.css`): the skin's rules are one step more specific
  than the console's, so they win whatever the load order. The console's own variables (`--canvas`, `--card`,
  `--card-line`, `--card-shadow`, `--nav-on`, `--head-bg`, `--row-hover`, `--ink-2`, `--ink-3`) are re-pointed at
  the skin's tokens under `html:root [data-skin="pb"] .console`, so light and dark follow without a second copy.
- Section navigation like the sidebar (open section blue with a left bar); serif page headings; KPI tiles with the
  round soft-shadowed icon badge; panels without hairlines (the blue-tinted shadow carries them); buttons 4px, the
  outline button blue; console fields 8px with the darker field border; tables with plain (not capitalised) headers,
  light-blue row lines and blue row hover; "Active"-type badges green; the phone section picker uses the skin's
  backdrop; plain text links in the console use the link blue.
- Unchanged and already so with the switch off (not regressions): the two phone selects in a user card have
  different widths.
- Checks: Overview, Users, Activity, Billing, Support, Knowledge base, New Chat and Document Chat settings,
  Instructions, Answer quality and Data quality on desktop, Overview and Users on 390px phone, light and dark,
  switch on and off; all 12 chat reference shots still match with the switch on; unit and E2E design tests pass
  (13).

## 11. Stage 5 notes (2026-12-11)

- Survey: 15 pages (sign-in, Home, Tools, EMI, Billing, API keys, Help & Support list and new conversation, 7 Admin
  console sections) x Light / Dark / System x 1440 / 768 / 390px, three runs: switch on, switch off, and the build
  from before Stage 1 (ee8b142, built in a separate worktree and served in place of `frontend/dist`). In-page checks
  on every shot: skin present or absent, leftover purple/magenta (today's accent and brand values in any colour,
  border, shadow or gradient), text contrast against its real background, touch targets under 44px at 390px, and a
  focus outline on each of the first 12 keyboard stops (1440px).
- Switch off vs before: 133 of 136 shots identical; the 3 others differ only in the "Last login" / "Joined" times.
- Switch on vs off: no leftover purple; contrast findings 206 -> 14 overall and none new; touch-target findings
  357 -> 354 and none new; focus findings unchanged (8, the Billing chart's day columns, already so).
- Fixed in this stage (all in `skin-pb.css`): avatars (`admin-console.css`, once loaded, restyles every `.avatar`,
  the sidebar's too: now one skin style, link blue on soft blue), the selected EMI amount preset (4.49:1 -> link
  blue; on phones the calculator's own `--accent`), the open calculator tab on a dark phone (4.31:1 -> `--accent`),
  the new-conversation Cancel button on phones (40px -> 44px).
- Devanagari: a Hindi and Marathi sample inside the skinned page renders in Noto Sans Devanagari with conjuncts and
  vowel signs intact.
- Chat check made permanent: `tests/e2e/test_e2e_chat_look.py` re-takes the 12 reference shots with the switch on and
  compares them with `tests/e2e/baselines/chat-look`. `capture_chat_look.py` now waits for Document Chat's heading
  (one earlier shot was taken before the lazy page was drawn).
- Note: the first selector in `skin-pb.css` reads `[data-skin="pb"], .mp`. The `.mp` part was added by the
  Marketplace work (it gives the Marketplace pages the light skin tokens) and was committed with Stage 3 by mistake.
  It only reaches elements inside `.mp`, which the chats never are, so it stays.
- Full non-golden test suite (2026-12-11, after the Marketplace commit):
  - E2E (`tests/e2e`): first run 6 failed / 101 passed. The Marketplace took "/", where the tests signed in; fixed by
    signing in at `/sign-in` and reloading at `/copilot` (1a18325), and `test_e2e_chat_look.py` now captures in a
    subprocess (Playwright's sync API cannot run inside the suite's event loop). Re-run of the changed files: 34/34
    pass; the untouched E2E files had passed in the first run.
  - Unit, integration and system tests (golden tests and `tests/test_voice_newchat.py`, which fails to collect, left
    out): 4787 passed, 44 failed, 1 skipped, 1 xfailed. All 44 also fail on the code from before the design refresh
    (ee8b142) in a clean worktree, and fail identically on today's code in a clean worktree: none is new, and none
    comes from local data. Most are API tests now answered 401 "Log in to continue".
