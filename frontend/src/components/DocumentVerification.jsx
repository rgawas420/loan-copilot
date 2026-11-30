import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";

// Admin > Loan management > Document verification (stage 6; decision 5: admins only). Partners upload a case's
// documents from the form; an upload is never treated as verified until an admin opens it and says so. A rejection
// needs a reason, which the partner sees next to the file. Every admin view of a file is in the activity log.

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const TONE = { pending: "warn", verified: "ok", rejected: "off" };
const kb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

function Row({ d, onDone }) {
  const [reject, setReject] = useState(false);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  async function act(status, why = "") {
    setErr("");
    try { await api.adminCaseDocReview(d.id, status, why); setReject(false); setReason(""); onDone(); }
    catch (e) { setErr(e.message); }
  }
  return (
    <tr>
      <td className="small nowrap">{when(d.uploaded)}</td>
      <td><b>{d.doc_label}</b><div className="small muted">{d.partner || d.email}<br />{d.email}</div></td>
      <td className="small"><a href={api.caseDocUrl(d.id)} target="_blank" rel="noopener noreferrer">{d.name}</a>
        <div className="muted">{kb(d.size)}</div></td>
      <td className="small"><span className={`tag ${TONE[d.status] || ""}`}>{d.status_label}</span>
        {d.reviewer && <div className="muted">{d.reviewer} · {when(d.reviewed_at)}</div>}
        {d.rejection_reason && <div className="err">{d.rejection_reason}</div>}</td>
      <td className="small">
        {reject ? (
          <div className="dv-reject">
            <input type="text" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why (the partner sees this)"
                   aria-label="Reason for rejecting" autoFocus />
            <button className="btn btn-primary btn-sm" disabled={!reason.trim()} onClick={() => act("rejected", reason)}>Reject</button>
            <button className="link small" onClick={() => setReject(false)}>Cancel</button>
          </div>
        ) : (
          <div className="row-gap">
            {d.status !== "verified" && <button className="btn btn-ghost btn-sm" onClick={() => act("verified")}>Verify</button>}
            {d.status !== "rejected" && <button className="btn btn-ghost btn-sm" onClick={() => setReject(true)}>Reject</button>}
            {d.status !== "pending" && <button className="link small" onClick={() => act("pending")}>Back to waiting</button>}
          </div>
        )}
        {err && <p className="err">{err}</p>}
      </td>
    </tr>
  );
}

export default function DocumentVerification() {
  const [status, setStatus] = useState("pending");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  // Only the newest request may fill the list, and a reload after Verify / Reject asks for the filter shown now (not
  // the one when the row was drawn): otherwise a slower or stale "Waiting" list could appear under "Rejected".
  const latest = useRef(0);
  const shown = useRef(status);
  shown.current = status;
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.adminCaseDocs(shown.current).then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, []);
  useEffect(() => { load(); }, [status, load]);
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Document verification {data?.counts?.pending > 0 && <span className="count">{data.counts.pending} waiting</span>}</h2>
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="pending">Waiting ({data?.counts?.pending ?? "…"})</option>
          <option value="rejected">Rejected ({data?.counts?.rejected ?? "…"})</option>
          <option value="verified">Verified ({data?.counts?.verified ?? "…"})</option>
          <option value="">All</option>
        </select>
        <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
      </div>
      <p className="hint">Documents partners uploaded for their cases (customer KYC and financial papers: handle them as such).
        Open each one before verifying. Files are kept for 180 days after upload, then deleted.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {data && (data.documents.length === 0 ? <p className="empty">Nothing here.</p> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Uploaded</th><th>Document</th><th>File</th><th>Status</th><th /></tr></thead>
            <tbody>{data.documents.map((d) => <Row key={d.id} d={d} onDone={load} />)}</tbody>
          </table>
        </div>
      ))}
    </section>
  );
}
