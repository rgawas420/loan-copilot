# Answer feedback review and resolution

Admin console → RAG quality → Feedback. Every disliked answer (New Chat and Document Chat) is reviewed, its cause
found and fixed at the source, re-run and verified; optionally the partner is told.

Code: `app/services/feedback.py` (lifecycle, queue, insights), `app/api/rag_admin.py` (`/api/admin/rag/feedback/...`),
`frontend/src/components/RagQuality.jsx` (`FeedbackReview`), tests `tests/test_feedback.py`, `tests/test_feedback_review.py`.

## Lifecycle

```
new (To review) → in_review → confirmed → fix_in_progress → resolved → verified
                ↘ needs_info (asked the partner; their reply moves it back to in_review)
                ↘ dismissed (reason required)   ↘ duplicate (of another item)
resolved / verified / dismissed / duplicate → reopen (new or in_review)
```

The server enforces the moves (`TRANSITIONS`). Each move has its own checks:

- **Dismiss** needs a reason: answer was right, partner misread, out of scope, cannot reproduce, or other.
- **Resolve** needs a root cause and a fix type. It also needs a note, unless the fix is a golden test.
- **Verify** needs a re-run made after the item was resolved.
- **Start review** assigns the item to you if nobody has it.
- **Create golden test** confirms the mistake if it was not confirmed yet. It does not resolve the item, because the
  fix itself still has to be made.

Every change becomes a row in `feedback_events`, and those rows are the timeline you see in the drawer.

## Queue

- **Filters:** status (or all open), rating, source, reason, root cause, priority, assignee (mine, unassigned, or a
  named admin), lender, date range, overdue, and a search over the question, answer and notes.
- **Paging and export:** the list shows 50 per page, and you can export it as CSV.
- **Quick-filter tiles:** To review, In review, Asked the partner, Confirmed, Fix in progress, Awaiting verify,
  Overdue, Unassigned.
- **Bulk actions (admins):** assign, set priority, dismiss with a reason, or mark as a duplicate. Each item that
  could not be changed is reported with the reason.
- **Default priority:** high for a wrong figure or wrong contact, normal for other dislikes, low for likes.
- **SLA:** set with `FEEDBACK_SLA_HOURS` (default `urgent:4,high:24,normal:72,low:168`). An open item older than its
  SLA counts as overdue.
- **Badge:** the Admin console badge in the sidebar, and the RAG quality tab, count dislikes to review plus overdue
  ones. While that count is above zero, RAG quality opens on Feedback.

## Review drawer

- **What the partner saw:** the partner's email, the language, their reason and comment, the earlier questions, the
  question and the answer. For Document Chat it also lists the file names.
- **How it was produced:** the trace, for New Chat answers only.
- **Re-run now:** asks the same question again, with the earlier questions, through today's pipeline as the admin.
  The new answer appears next to the old one and is kept in the timeline. It counts as the admin's usage, and it
  works for New Chat only, because Document Chat needs the partner's files.
- **Triage:** assignee, priority, root cause, fix and lender. The lender is filled in from answer monitoring when the
  answer named exactly one lender. Links go to Knowledge base, Lender preferences and Instructions.
- **Decide:** only the moves allowed from the current status, each with a note.
- **Partner:** see below.
- **Timeline:** all changes, plus internal notes.

## Document Chat feedback

A 👍 or 👎 in Document Chat now also reaches this queue (`source='doc_chat'`). It stores the question, the answer
text and the names of the files the answer used, never the files themselves. When the chat is deleted or expires,
the snapshot is blanked (`purged=1`), but the row and its review are kept. If the partner takes the rating back
while the item is still new and unassigned, the item is removed.

## Partner messages (`FEEDBACK_NOTIFY`, off by default)

When it is on:

- **Ask the partner:** sends your question to the partner's Help & Support inbox as a new conversation started by
  support, waiting for them. The item moves to `needs_info`. When the partner replies, the reply goes into the
  timeline and the item moves back to `in_review`.
- **Tell them it is fixed:** shown on resolved or verified items. The message is prefilled in the partner's language
  (English, Hindi or Marathi) and sent through the same conversation, and `partner_notified_at` is recorded.
- **Nothing is sent automatically.** Dismissing an item never messages the partner.

## Permissions

- **Admins:** can do everything.
- **Support Managers:** see the queue, drawer and insights under Support desk → Answer feedback. They can add notes,
  ask the partner and tell them it is fixed. They cannot change a status, triage, re-run, run bulk actions or create
  golden tests.
- **Partners:** never see this module.

## Migration

The migration runs automatically at startup and only adds things:

- It adds new columns to `answer_feedback` and creates the new `feedback_events` table.
- Old `golden` items become `resolved` with fix type `golden_added`.
- Each existing row gets one `imported` event, so it has a timeline.
- The old `PUT /feedback/{id}` endpoint (new / confirmed / dismissed) still works.

## Insights

Insights cover the last 4, 12, 26 or 52 weeks:

- Dislikes per week for each chat. Each count is shown against all answers given (from `answer_daily`) and against
  rated answers.
- Top root causes, partner reasons, and lenders with confirmed mistakes.
- Average time to resolve, the share of resolved items that were verified, and the number reopened.

## Release

1. Deploy. The migration runs on startup; check that `/api/admin/rag/feedback/meta` answers.
2. Review the queue with `FEEDBACK_NOTIFY=off` for a while.
3. Turn on `FEEDBACK_NOTIFY=on` when the team is ready to message partners.
