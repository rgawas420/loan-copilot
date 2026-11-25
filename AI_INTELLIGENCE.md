# AI Intelligence: admin guide

This section of the Admin console controls how answers are presented and the order lenders appear in. You can use it
without changing any code. It sits on top of the app's existing answers and rules.

**Three things it can never do:** change a figure, change who is eligible, or change who can see what.

Find it under **Admin console > AI Intelligence**: Instructions, Lender preferences and Playground. Only admins can open
it.

## 1. The engine switch

Nothing here reaches partners until the server setting `AI_ENGINE` says so. The top of each screen shows its state.

| Setting | What happens |
|---|---|
| `off` (default) | The app behaves as it did before this section existed. You can still write rules and try them in the Playground. |
| `shadow` | The app records what each answer was about. Answers do not change. |
| `on` | Published rules apply, lenders are ordered by eligibility band, every lender claim is checked, and partners see a verification status. |

`on` applies to every partner at once. There is no way to switch it on for only some partners.

## 2. How rules work

A rule goes through these stages:

| Stage | Meaning |
|---|---|
| **Draft** | Being edited. Reaches nobody. A rule has one draft at a time. |
| **Published** | Live. It can no longer be edited: editing starts a new draft. |
| **Retired** | Was live once. You can roll back to it. |
| **Deactivated** | Out of force at once. Its versions are kept. |

**Roll back** publishes a copy of the older version as a new version, so the history only grows. If a draft is open at
the time, its number changes and it must be reviewed again.

**Which rule applies.** One rule applies to an answer. The rule with the most conditions wins, then the higher priority,
then the newest version. An empty condition group matches everything. Two live rules with the same conditions, priority
and dates are refused, because nothing could decide between them.

Rules do not add together. If a specific rule wins, a general rule's text is not used for that answer.

Use **Check** to test a rule without saving it. Every change is recorded with your name, and appears in the rule's
**History** and in Activity.

## 3. Instructions

An instruction rule changes the structure and wording of an answer. It can say which sections to show, what to explain
and in what order. Each admin screen has its own address, for example `#/admin/ai_response` for Instructions and
`#/admin/ai_lender` for Lender preferences.

**Start from a template.** **New rule** offers these:
- Shorter answers for one loan type
- Lead with eligibility and EMI
- Documents as a checklist
- Bank statement summary first
- Plain wording
- Blank rule

Each template fills in the editor; nothing is saved until you press **Save draft**. **Add today's layouts as drafts**
restates the current customer-case, bank statement, financial and GST layouts. Publishing one of those changes nothing
until you edit it, and the editor says so.

**The editor.**
- **Applies when.** Every condition shows its plain name. Question types also show an example question, for example
  "Codes, payouts and rates tables: *What is the UM code and payout for Axis LAP?*". Tick only what the rule is for.
- **Layout and tone.** Tick exactly one question type that has a built-in layout (customer case, bank statement,
  financials, GST), then press **Arrange the sections**. You can:
  - include or hide each section;
  - move it up or down;
  - make it short, normal or detailed.

  The bankers table and "Sources and verification status" cannot be hidden. You can also choose:
  - a tone (plain or formal);
  - a style friendly to partners who mix Hindi and English (figures, lender names and headings stay as given);
  - what the answer ends with (the next step, or the documents to collect).
- **Instructions (presentation only).** Free text, for anything the controls do not cover.
- **Advanced.** Priority and effective dates.
- **As you type**, the editor shows:
  - the rule in one sentence ("Applies to customer case in New Chat, for Home Loan …");
  - what publishing would do: which live rules it beats or loses to, and a warning if another rule always wins over it,
    if it changes nothing, or if its dates have passed;
  - a free preview (no AI): the sections in order with their lengths, and the exact text added to the AI's
    instructions.

**Publishing** opens a confirmation with that summary. With the engine on it says "This goes live for all partners
now".

**What a rule cannot do.** The app refuses text that tries to:
- change figures;
- drop citations;
- reveal file names;
- promise approval;
- ask for invented values;
- set aside the app's rules;
- **hide or filter lenders** ("show only public banks", "do not show NBFCs").

Each refusal says what to write instead. To put some lenders first, use Lender preferences: they reorder lenders and
never hide one. This check catches plain wording, not every possible phrasing. The fixed rules and the answer checks
still apply either way.

**After the answer (`RESPONSE_RULES_V2=on`).** When a rule sets sections, the app checks the written answer in code:
- Sections out of order, or most of them absent: the answer gets the existing single rewrite.
- One section left out (the model shows only sections with content), or a "short" section that runs long: recorded
  only.

**Shadow (`RESPONSE_RULES_V2=on`).** **Run in shadow (7 days)** on a draft records the answers it would have shaped.
Partners see nothing of it. Publishing or discarding the draft ends the shadow.

**How a rule is doing.** Each rule card shows, for the last 30 days of answers still kept:
- answers shaped;
- thumbs up;
- how often answers followed its sections, and how many were rewritten;
- average length;
- "insufficient evidence".

Each is compared with answers to the same kind of question that no rule shaped. Shadow drafts show the same figures
for the answers they would have shaped.

**Keep these two.** "Customer Profile" and the bankers table are read back by follow-up questions. If an answer loses
them, the app adds them back.

**Answers rules cannot reach.** The app writes these itself, so no rule changes them:

- small talk and clarifying questions
- noted customer details and undo
- banker-only lists
- requests for a missing loan type or city
- "not found" replies
- web and official-site answers

## 4. Lender preferences

Eligibility always comes first. Every lender is placed in one of four bands, always shown in this order:

| Band | Meaning |
|---|---|
| **Eligible** | Every loaded rule passes. |
| **Conditional** | No rule fails, but a deviation needs approval or a customer detail is missing. |
| **Not verified** | The app has no rules for this lender, or its rules say nothing about the customer's property type. |
| **Not eligible** | A rule fails. |

A preference rule only sets the order **inside** a band. It can never move a lender to another band or change its result.
**Lender policy does not belong here.** Minimum CIBIL, insurance, LTV and similar go in Data quality › Policy facts,
so the rules engine decides with them. The screen points there, and so does a warning on a rule named like a policy.

**Named lenders must match the app's lender list.** Write the lender's name only ("HDFC Bank", not "HDFC HL"), without
numbering or a product. A name the app does not know moves nothing; the editor and the rule card list such names.

- List **named lenders** and **lender types** in the order you want. Named lenders come first.
- Lenders you don't list come last in their band.
- There are no scores or weights, and payout cannot be used.

**Confirm lender types first.** A type preference only applies to lenders whose type is confirmed in Admin > Institutions.
An unconfirmed type is treated as unknown, so a rule like "public banks first" orders nobody until types are confirmed.

**What partners see.** When a rule sets the order, the answer says it is 9paisa's own preference (for example "rule v2")
and not the lenders' terms or any sign of approval. Rule names stay in the admin screens.

**Limits to expect:**

- Only the bankers shown in the answer move. "Show more bankers" works as before, so a preferred lender outside the first
  ten is not pulled up.
- Lenders a rule ranks equally are in alphabetical order, so every chat gives the same result.
- Chat customers cannot reach Eligible yet, because chat does not capture overdue and settled accounts.

## 5. Verification status

With the engine on, each answer shows one status.

| Status | Meaning |
|---|---|
| **Verified** | Every cited source is official, every statement was checked, and nothing is open. |
| **Conditional / Requires Confirmation** | Supported, but something is open: a weaker source, a stale edition, or a lender still to confirm. |
| **Insufficient Evidence** | Some of it could not be supported, or a lender detail was removed. |
| **Not Verified** | The app holds nothing on this. |

Expect most answers to say Conditional. Verified is meant to be rare until more facts come from lenders' own documents.
Document Chat stops at Conditional, because it checks figures but not each statement.

**If a lender claim fails its check,** the model rewrites the answer once. If it still fails, the line is removed and the
answer says so. During streaming a partner can briefly see the text before it is corrected.

## 6. Playground

Use it to try a draft on a made-up customer before you publish it.

1. Enter a question, and customer details if you want lender results.
2. Under **Compare the published rules with**, choose a draft or an older version.
3. Press **Preview (free, no AI)**. You get the rule used, the text added to the prompt, lender bands and order, the
   calculations and the evidence, side by side.
4. To see real answers, tick the cost line and press **Run with AI**. This spends the monthly AI budget.

- **Use made-up customers only.** The app refuses anything that looks like a PAN, Aadhaar, mobile number or email.
- **Nothing is saved** to a chat, case, answer log or anyone's usage. Runs with AI are noted in Activity.
- **Partner documents can't be opened here,** so Document Chat answers can't be tried.
- The first preview after a server restart can be slow.

## 7. Technical reference

| What | Where |
|---|---|
| Turn context, the flag and the preview override | `app/intelligence/context.py` |
| Rule store (`ai_rules`, `ai_rule_versions`, `ai_rule_events`) | `app/intelligence/rule_store.py` |
| Rule matching, seeds, templates, protected tables and sections, shadow | `app/intelligence/instructions.py` |
| Plain words, warnings, outcome and preview | `app/intelligence/guide.py` |
| After-answer section check (`RESPONSE_RULES_V2`) | `app/intelligence/layout_check.py` |
| Per-rule quality | `app/intelligence/quality.py` |
| Bands | `app/intelligence/bands.py` |
| Lender order | `app/intelligence/preference.py` |
| Lender check and status | `app/intelligence/validator.py` |
| Playground | `app/intelligence/playground.py` |
| Admin API, signed-in admins only | `app/api/ai_rules.py`, `/api/admin/ai-rules` |

Rollout, rollback and what to watch are in [AI_INTELLIGENCE_RELEASE.md](AI_INTELLIGENCE_RELEASE.md).
