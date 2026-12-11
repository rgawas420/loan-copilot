# Design refresh: the Paisabazaar-style look

Every screen, **New Chat** and **Document Chat** included (since Stage 6), can switch to a look modelled on the Paisabazaar website: its
colours, fonts (Poppins, with Roboto Serif for page titles), corners, shadows and table style. The product stays
**9PAISA**: same logo, name, icons and text. Only the style was copied, none of Paisabazaar's assets.

It is one switch, `DESIGN_SKIN`, off by default. With it off, the app looks exactly as it did before.

Plan and decisions: `DESIGN_REFRESH_PROMPT.md`. Measured values, contrast checks and per-stage notes:
`DESIGN_REFRESH_AUDIT.md`.

## The switch

| `.env` key | Value | Who sees the new look |
|---|---|---|
| `DESIGN_SKIN` | `off` (default) | Nobody. No element carries the skin and the new fonts are not even downloaded. |
| | `admin` | Admins, once signed in (every page, the two chats included). The sign-in page keeps today's look, because the server does not know who is signing in yet. |
| | `on` | Everyone, the sign-in and sign-up pages included. |

The browser reads it on each page load (`/api/auth/me` per account, `/api/auth/config` for the sign-in page). A
change takes effect after a restart and a page reload; no rebuild is needed.

## Rolling it out

1. **Deploy** the build as usual. With `DESIGN_SKIN` unset nothing changes for anyone.
2. **Admins first.** Set `DESIGN_SKIN=admin` in the server's `.env` and restart (`docker compose restart app`). Sign
   in as an admin and go through Home, Tools, Billing, Help & Support and the Admin console, in Light and Dark (user
   menu > Theme) and on a phone. Open New Chat and Document Chat: they carry the new look too (cards, composer, bubbles, tables).
3. **Everyone.** Set `DESIGN_SKIN=on` and restart. Partners, customers and Banking Partners see it from their next
   page load, the sign-in page included.

## Switching it off

Set `DESIGN_SKIN=off` (or remove the line) and restart. Every page returns to today's look on the next reload. No data
is involved, so there is nothing to migrate or undo.

## What changes

- **Fonts:** Poppins for text, Roboto Serif for page titles. Hindi and Marathi still render in Noto Sans Devanagari,
  which stays second in the font list.
- **Colours:** blue `#0066ff` for buttons, links and the open page; violet `#7a1cff` only for each page's one main
  action (sign-in Continue, Start a conversation, Upgrade plan, Calculate, Pay, ...); green badges; blue-tinted card
  shadows. The Razorpay checkout follows the blue.
- **Shapes:** buttons with 4px corners (the main action 8px), cards 8-12px, outline buttons blue, fields with a
  darker border that meets the 3:1 contrast rule.
- **Pages:** sign-in, sign-up and Banking Partner registration (white card on a blue wash), the sidebar (open page
  blue with a bar on the left), Home, Tools and the calculators (chart colours too), Billing, API keys, Help & Support
  (list, filters, new conversation; the conversation itself keeps its WhatsApp-style pane), the Banking Partner
  portal, the password dialog, and every Admin console section.
- **Dark mode:** follows Light / Dark / System like today. Paisabazaar has no dark theme, so the dark colours are the
  same blues on the navy of its footer (`#0e0f20`).

### Tokens

| Variable | Today | New, light | New, dark |
|---|---|---|---|
| `--font` | Inter | Poppins, Noto Sans Devanagari, system fonts | same |
| `--font-display` | – | Roboto Serif, Noto Sans Devanagari, Georgia | same |
| `--bg` / `--bg-side` | #ffffff / #f9f9f9 | #ffffff / #f7f8fa | #0e0f20 / #0a0b18 |
| `--surface` / `--surface-2` | #f4f4f4 / #ffffff | #f7f8fa / #ffffff | #171a2e / #14162a |
| `--line` / `--input-line` | #e3e3e3 / – | #e4e4e3 / #8f9194 | #2a2d45 / #5a5f7a |
| `--text` / `--text-body` | #0d0d0d / – | #1c1d1f / #373a3e | #eef0f6 / #d6d9e3 |
| `--muted` / `--faint` | #5d5d5d / #8f8f8f | #6a6d71 / #707377 | #a9adbd / #8a8fa3 |
| `--accent` / `--link` | #5b45e0 / – | #0066ff / #005ce6 | #5c9dff / #5c9dff |
| `--accent-soft` | #efecfe | #f2f7ff | #14274d |
| `--brand` (filled buttons) | purple-magenta gradient | #0066ff | #0f62f0 |
| `--cta` (main action) | – | #7a1cff | #8f45ff |
| `--ok` / `--ok-soft` | – | #0e471e / #def3e4 | #7fd9a0 / #12301f |
| `--shadow` | grey | 0 2px 10px rgba(52,105,203,.12) | 0 2px 10px rgba(0,0,0,.45) |
| `--r` (corners) | 12px | 8px | 8px |
| chart series 1 / 2 | #257de0 / #f47230 | #0066ff / #c56a12 | #5c9dff / #f2a24d |

## How it works (for developers)

- All styling is in `frontend/src/skin-pb.css`, every rule under `[data-skin="pb"]`. `App.jsx` puts that attribute
  on the page area (New Chat and Document Chat included), the sidebar and the password dialog. `AuthScreen.jsx` and the Banking Partner registration put it on the sign-in screens.
- `frontend/src/skin.js` loads the two fonts only when the switch is on and gives Razorpay its colour.
- `app/services/design_skin.py` reads the switch; `app/api/accounts.py` reports it.
- New CSS for any page: write it in `skin-pb.css` under `[data-skin="pb"]`. Never put skin values on `:root`, or
  they leak into the look with the switch off. The chats' rules are the "Stage 6" block at the end of the file.
- The violet main-action style is the `btn-cta` class. With the switch off it has no rules.

## Tests

| What | Where |
|---|---|
| Switch parsing, who sees it, `/me` and `/config` | `tests/test_design_skin.py` |
| Skin on: sign-in, sidebar, pages and both chats skinned, main action violet; skin off: nothing skinned, no fonts fetched | `tests/e2e/test_e2e_design_skin.py` |
| New Chat and Document Chat match their reference shots, switch off (`baselines/chat-look`) and switch on (`baselines/chat-look-skin`); 12 shots each: light/dark, desktop/phone | `tests/e2e/test_e2e_chat_look.py` |

If a later change to New Chat or Document Chat is meant to change how they look, re-take the reference shots and
commit them with that change: switch off with `python tests/e2e/capture_chat_look.py` (writes
`tests/e2e/baselines/chat-look`), switch on with `python tests/e2e/capture_chat_look.py tests/e2e/baselines/chat-look-skin --skin`.

## Final check (Stage 5, 2026-12-11)

Every in-scope page (sign-in, Home, Tools, EMI calculator, Billing, API keys, Help & Support list and new
conversation, and the Admin console's Overview, Users, Billing, Knowledge base, Support, Data quality and
Instructions) in Light, Dark and System, at 1440, 768 and 390px wide (136 screenshots per run).

- **Chats unchanged:** with the switch on, all 12 New Chat and Document Chat shots match the references.
- **Switch off = before:** the same 136 shots taken with the switch off and with the build from before the refresh
  match, except the "Last login" and "Joined" times on the phone Users page (the clock moved between runs).
- **Skin on:** every page carries the skin; no leftover purple or magenta in any colour, border, shadow or gradient.
  Compared with the switch off, no new text under 4.5:1 contrast (3:1 for large text), no new touch target under
  44px on phones, and no keyboard stop lost its focus outline. Overall the new look reads better: text under the
  contrast minimum fell from 206 findings to 14 across the 136 shots.
  The first pass found 4 and fixed them: the avatar initials and a selected EMI amount preset (blue on light blue,
  4.49:1), the open calculator tab on a dark phone (4.31:1), and the new-conversation Cancel button on phones (40px).
- **Hindi and Marathi:** render in Noto Sans Devanagari inside the new font stack, conjuncts and vowel signs intact.
- **Seen, already so with the switch off:** the Knowledge base "Vector store" tile's long value wraps in large
  type at 768px; the API keys warning sign sits on its own line; the two selects in a phone user card differ in width;
  the Billing chart's day columns take keyboard focus without an outline; many toolbar buttons and selects are under
  44px on phones (357 findings with the switch off, 354 with it on).

Survey method and the test-suite result: `DESIGN_REFRESH_AUDIT.md` §11.
