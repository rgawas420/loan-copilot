// Shared pieces of the two account reviews (CHANNEL_PARTNER_AUDIT.md section 3): Admin > Banking Partners
// (BankerReview.jsx) and Admin > Channel Partners (PartnerReview.jsx). The decision box writes the message or reason
// the applicant sees; approving needs none.

export const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
export const TONE = { pending: "warn", changes_requested: "warn", approved: "ok", rejected: "off" };
export const DECISIONS = [["approved", "Approve"], ["changes_requested", "Ask for changes"], ["rejected", "Reject"]];

/** The decision being written: act is "approved" / "changes_requested" / "rejected". */
export function DecisionBox({ act, note, setNote, busy, onConfirm, onCancel, approveText }) {
  return (
    <div className="ba-decide">
      {act === "approved" ? <p>{approveText}</p> : (
        <label className="ba-note-field">
          <span>{act === "rejected" ? "Reason (the applicant sees this)" : "What to change (the applicant sees this)"}</span>
          <textarea rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} autoFocus />
        </label>
      )}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" disabled={busy || (act !== "approved" && !note.trim())} onClick={onConfirm}>
          {busy ? "Saving…" : `Confirm: ${DECISIONS.find(([k]) => k === act)[1].toLowerCase()}`}
        </button>
        <button className="link small" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}
