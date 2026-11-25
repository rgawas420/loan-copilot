# 9paisa Loan Copilot: improve Response instructions (design, answer quality, ease of use) (staged build prompt)

Act as a principal SaaS product designer, senior full-stack developer (FastAPI + React) and AI/RAG engineer, working in
the existing 9paisa Loan Copilot repo (branch `byok`).

The feature is **Admin console › AI Intelligence › Instructions** ("Response instructions"), with its siblings
Lender preferences and Playground. An admin writes a rule that shapes how New Chat and Document Chat answers are
presented: sections, order and wording. The rule never changes figures, results, eligibility or permissions.
- The admin guide is `AI_INTELLIGENCE.md`; the rollout notes are `AI_INTELLIGENCE_RELEASE.md`.
- The code:
  - `app/intelligence/instructions.py`: matching, the text added to the prompt, seeds;
  - `app/intelligence/rule_store.py`: drafts, versions, lint, conflicts;
  - `app/intelligence/playground.py`;
  - `app/api/ai_rules.py`;
  - `frontend/src/components/AIRules.jsx` and `AIPlayground.jsx`.

**Goal.** Make the feature easy for a non-technical admin to use correctly, and make it measurably improve answers:
1. **Design:** a clear, guided screen that works on a laptop and at 390 px, in light and dark.
2. **Answer quality:** rules that reliably produce the layout the admin asked for, checked and measured, not hoped
   for.
3. **Ease of use:** plain words, templates, a live preview next to the editor, and no way to confuse it with lender
   policy.

This is an upgrade, not a rewrite. Work one stage at a time. After each stage, stop and report what changed, the test
results and anything you found. Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy and safety (unchanged by this work)**
- A rule shapes presentation only. It can never change a figure, a lender's result or band, eligibility, a
  citation, a verification status or who can see what. The app's fixed rules and answer checks always run after it
  and win.
- The app's own answers stay out of reach of rules (`FIXED_BY_APP`): small talk, clarifications, noted details,
  banker-only lists, missing loan type or city, "not found", and web answers.
- "Customer Profile" and the bankers table stay as they are (follow-ups read them back).
- Partners never see source file names; rule names stay in admin screens.
- Only admins can open these screens. Every change is recorded with who and when.

**Process**
- **Production has `AI_ENGINE=on`: a published rule reaches every partner at once.** Do not publish, edit or delete
  rules on the server, change its `.env`, or deploy without the user's explicit OK.
- Do not run golden tests or the release gate without the user's OK (about Rs 420, 1.5 hours).
- No new model call in the partner's answer path without asking first (Rs 50,000/month cap). Admin-side helpers that
  call a model (for example "suggest wording") must show the cost first, as the Playground's "Run with AI" does, and
  count against the cap.
- Do not commit unless asked. Check `git status` first; leave unrelated changes alone.
- Behaviour changes for partners sit behind a switch (`RESPONSE_RULES_V2=off|on`, default `off`). Admin-only screen
  changes may ship without one. Existing rules and their history keep working, and nothing stored is migrated in
  place or deleted.

---

## 2. What exists today (confirm in Stage 0)

- **Rule form:** name, priority, effective dates; conditions "Applies when"; free-text "Instructions
  (presentation only)"; "Required sections, one per line"; checklist order and detail; a note.
- **Conditions:** chat type (new chat, recommendation follow-up, document chat, recommendation); loan product;
  question type (14 internal intents shown as words: "customer case", "table lookup", "statement analysis" ...);
  customer profile.
- **Matching:** one rule per answer. The most conditions win, then the higher priority, then the newest version.
  Rules do not combine.
- **Text sent to the model:** a fixed preamble, the admin's text, "use these sections in this order", and, for
  customer cases, the anchors (`instructions._text`).
- **Lint:** about 7 regular expressions that refuse plain attempts to change figures, drop citations, reveal file
  names, promise approval, ignore rules, invent values, or rename the protected tables. No check runs after the answer
  to see whether the required sections actually appeared.
- **Lifecycle:** draft, published, retired, deactivated; roll back; History; Activity.
- **Playground:** a made-up customer; published rules against a draft, side by side; "Preview (free, no AI)" shows the
  rule chosen and the text added; "Run with AI" shows real answers at a cost.
- **Seeds:** "Add today's layouts as drafts" restates the customer-case, bank statement, financial and GST layouts.
- **Tracing:** `chat.py` records the response rule used in each answer's trace.

**Found in production on 2026-11-25** (read only):
- There are 6 rules, and no response rule is in force: the only one, "Home loan", is inactive.
- Two **published lender-preference rules** are named "cibil issue" and "insurance nil". They are condition sets
  (Home Loan and LAP, Pune, amount and credit-score ranges) with no visible ordering purpose. They look like lender
  policy entered in the wrong screen. Lender preferences only reorder lenders inside a band, so these probably do not
  do what their author intended.
- So the feature is barely used, and at least once it has been misunderstood. Stage 0 confirms this with the user
  before anything is changed.

---

## 3. What to build

### 3a. Ease of use: a guided editor

- **Start from a goal, not a blank form.** Offer templates as the first choice, each a complete draft the admin can
  adjust:
  - "Shorter answers for one loan type";
  - "Lead with eligibility and EMI";
  - "Documents as a checklist";
  - "Hinglish-friendly plain wording";
  - "Bank statement summary first";
  - today's layouts (the seeds).
- **Plain-language conditions.** Each condition shows a sentence the admin can read back, for example: "Applies to:
  New Chat customer cases for Home Loan, salaried customers". Question types get partner-facing names and a one-line
  example question each (for example "Customer case: *Salaried, 32, 85k, wants 60L HL in Pune*"). Internal intent ids
  never show.
- **Structured layout builder** beside the free text:
  - sections chosen from the layout's known sections (drag to reorder, tick to hide where hiding is allowed);
  - an optional length per section (short / normal / detailed);
  - tone options (plain / formal; English / simple Hinglish terms);
  - "always end with" (next step, or documents to collect).

  The builder writes the rule's spec. Free text stays for what the builder cannot express.
- **Live preview beside the editor.** It is the Playground's free preview (no model): which rule would win, the exact
  text added, and a sample of a stored, made-up answer re-laid in the chosen section order. One click runs the real
  thing with AI, with the cost shown and accepted first.
- **Explain the outcome before publishing.** A plain summary of what this rule will affect:
  - which question types and loan types;
  - which live rules it beats or loses to, and why;
  - a warning when it changes nothing (same as today's layout), when another rule always wins over it, or when its
    dates have passed.
- **Separate it clearly from lender policy.** Lender preferences say, at the top, that they only reorder lenders
  inside a band. A lender rule whose name or conditions look like policy ("cibil", "insurance", "LTV", "FOIR",
  amounts as rules) gets a nudge: "Lender policy belongs in Data quality › Policy facts", with a link. Stage 0 decides
  what to do with the two production rules (section 2).
- **Lint messages that teach.** Each refusal says what to write instead. For example, "Instructions cannot change
  figures" becomes "Say how to present figures (for example 'show the EMI first'); the figures themselves come from
  the app."

### 3b. Answer quality: check, measure, learn

- **Check after the answer (code only).** When a rule sets required sections, check the written answer:
  - are the sections present, and in order;
  - are length limits roughly kept.

  Record the result in the answer's trace. With `RESPONSE_RULES_V2=on`, a missing required section triggers the
  existing single rewrite path (as the lender check does), never a second model call beyond it. If it still fails,
  the answer goes out as is and the miss is recorded.
- **A per-rule quality panel** (admin):
  - answers served;
  - thumbs up / down and the feedback queue for answers it shaped;
  - section-compliance rate;
  - average length;
  - validation failures;
  - "Not verified" share.

  Compare each with the same question types before the rule, or with no rule, over the same period. Read from the
  answer log and feedback that exist, adding columns only where the trace lacks them.
- **Shadow first.** A draft can run in shadow for a set period with `RESPONSE_RULES_V2=on`. The app builds the prompt
  with the draft and records the outcome (rule chosen, the text it would add, a code-only section check on the
  published answer), without changing what partners see. No extra model calls.
- **Better seeds.** Generate the "today's layout" drafts from the fixed rules as now, and also add the templates from
  3a. Each states its intended effect in one line.
- **Tighter prompt text.** Review `_PREAMBLE`, the section instruction and the anchors with the golden cases' style in
  mind. Keep them short and concrete; avoid repeating the fixed rules.

### 3c. Design

- **Rule list:** one card per rule showing:
  - a status chip (Draft / Live / Scheduled / Retired / Inactive);
  - the plain "Applies to" sentence;
  - version, last change and by whom;
  - its quality line (served, thumbs, compliance).

  Filter by status and by question type.
- **Editor layout:** form on the left, live preview on the right; stacked at 390 px with the preview below.
- **Publishing:** "Publish" opens a short confirm showing the outcome summary (3a), the Playground result, and "This
  goes live for all partners now (AI_ENGINE is on)".
- **Empty states:**
  - no rules yet: templates;
  - no answers yet: how to try one in the Playground.
- **Look:** the app's existing components and styles (`frontend/src/styles.css`). Check light, dark and 390 px;
  keyboard and screen-reader labels on every control.

---

## 4. Constraints in this codebase

- `rule_store` keeps every version and event. New spec fields are optional, so an old spec without them means "as
  before". The lint stays a first check, not the protection.
- `instructions.choose` stays deterministic: the same turn always gets the same rule.
- The Playground refuses PAN, Aadhaar, mobile and email; keep that for every new preview.
- `instructions.signature()` keeps saved answers from being reused after a publish; include any new fields.
- Admin API under `/api/admin/ai-rules`, admins only.

---

## 5. Stages

### Stage 0: Audit and decisions (no product code)
- Confirm section 2. Read the 6 production rules (read only, with the user's OK to read the server), the answer log's
  rule traces, and the feedback on answers they shaped. Note what each rule does today.
- List the usability problems with screenshots of today's screens (laptop and 390 px).
- Write `RESPONSE_INSTRUCTIONS_AUDIT.md`. Ask the user, in one message:
  1. Which templates to offer (3a list).
  2. Whether the after-answer section check may trigger the existing rewrite (`RESPONSE_RULES_V2=on`) or only record.
  3. What to do with "cibil issue" and "insurance nil": deactivate and re-enter as Policy facts, keep, or ask the
     author.
  4. Whether to add an admin-side "suggest wording" model helper (with cost shown), or none.
  5. Hinglish tone: offer it or not.
- Run the non-golden suites and record the baseline.

### Stage 1: Plain words and guidance (admin screens only)
- Question-type names and examples, the "Applies to" sentence, the policy nudge on lender preferences, teaching lint
  messages, empty states.
- Tests: labels for every condition value; the sentence for combinations; lint messages.

### Stage 2: Templates and the layout builder
- Templates as drafts; the structured builder writing the spec; the free text kept.
- Tests: every template validates and conflicts with nothing; builder output round-trips; old specs load unchanged.

### Stage 3: Live preview and the outcome summary
- Preview beside the editor (free); which rule wins and why; warnings (no effect, always beaten, expired); the
  publish confirm.
- Tests: the summary for winning, losing and no-effect rules; the Playground's personal-data refusal still holds.

### Stage 4: Answer quality, behind `RESPONSE_RULES_V2`
- The after-answer section check and its trace; the single rewrite when allowed; shadow drafts.
- Tests: present and missing sections; no second model call; switch off means answers are byte for byte as before.

### Stage 5: The quality panel
- Per-rule metrics against a baseline period; the rule list cards.
- Tests: the metrics from a seeded answer log and feedback.

### Stage 6: Tests, documents and release plan
- System and E2E tests (create from a template, preview, publish, roll back; 390 px light and dark).
- Update `AI_INTELLIGENCE.md` and `AI_INTELLIGENCE_RELEASE.md`. Release: screens first; then `RESPONSE_RULES_V2=on`
  in shadow; then on.
- Golden tests only with the user's OK.

---

## 6. Wording on screen

- Plain and specific. Say what the rule will do to an answer, for example: "Home Loan customer cases will start
  with eligibility and EMI", not "intent customer_case matched".
- Never imply a rule changes lender results or approval.
- Keep "Published rules reach partners' answers" visible whenever the engine is on.

---

## 7. Final acceptance

- A new admin can create, preview and publish a layout rule from a template in under five minutes, without reading
  the guide, and can tell from the screen exactly which answers it affects.
- Lender preferences can no longer be mistaken for lender policy.
- Each rule shows whether its answers follow its layout, and how partners rate them.
- With `RESPONSE_RULES_V2=off`, every existing test passes unchanged and partners' answers are as before.
- No model call added in the answer path beyond the existing single rewrite; the full non-golden run passes.
