import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import "./enquiry.css";

// "Talk to a loan expert" (app/services/enquiries.py). Any link to #talk-to-expert opens the form; the visitor's
// private link (?enquiry=<token>) opens the status view with the team's replies. Admins answer in Admin > Enquiries.

export const ENQUIRY_HASH = "#talk-to-expert";
const TOPICS = [
  ["readiness", "Am I ready for a loan?"],
  ["rejection", "My loan was rejected"],
  ["emi_burden", "Too many EMIs or a missed EMI"],
  ["closure", "Loan closure, NOC or settlement"],
  ["credit_score", "Improve my credit score"],
  ["business", "Business credit or a business loan"],
  ["employer", "Credit wellness for my employees"],
  ["other", "Something else"],
];
// The topic a page starts with (its slug in loanHealthPages.js).
const PAGE_TOPIC = {
  "loan-readiness-check": "readiness", "loan-documents-checklist": "readiness", "too-many-loan-enquiries": "readiness",
  "why-loans-get-rejected": "rejection", "loan-rejection-recovery-plan": "rejection",
  "emi-burden-check": "emi_burden", "managing-multiple-loans": "emi_burden", "missed-emi-help": "emi_burden",
  "loan-closure-noc-and-settlement": "closure", "business-credit-health": "business", "employee-credit-wellness": "employer",
};
const STATUS = { new: "Received", contacted: "In progress", follow_up: "In progress", resolved: "Resolved", closed: "Closed" };
const CONSENT = "I agree that 9paisa may use these details to contact me about this enquiry by call, WhatsApp or email. I can withdraw this consent at any time.";
const when = (iso) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

function Field({ label, children, wide }) {
  return <label className={`eq-field${wide ? " eq-wide" : ""}`}><span>{label}</span>{children}</label>;
}

const PARTNER_CONSENT = "I confirm my client agreed that I share these details with 9paisa for this enquiry.";

/** who: {kind: "general" | "partner", name, email} of the signed-in account (GET /api/enquiries/me). */
function Form({ slug, topic, who, onSent }) {
  const partner = who.kind === "partner";
  const [form, setForm] = useState({ name: who.name || "", email: who.email || "", mobile: "", topic: topic || PAGE_TOPIC[slug] || "",
    message: "", company: "", client_name: "", loan_amount: "", consent: false, website: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onSent(await api.enquirySend({ ...form, page: window.location.pathname }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return <form className="eq-form" onSubmit={submit}>
    {partner ? <>
      <p className="eq-partner eq-wide"><strong>Channel Partner: {who.name || who.email}</strong> Our reply will come to <b>Help &amp; Support</b> in your 9paisa account, where you can answer back.</p>
      <Field label="Client's name *"><input required maxLength={80} value={form.client_name} onChange={set("client_name")} placeholder="Who the loan is for" /></Field>
      <Field label="Loan amount (₹)"><input inputMode="numeric" maxLength={14} value={form.loan_amount} onChange={set("loan_amount")} placeholder="For example 25,00,000" /></Field>
    </> : <>
      <Field label="Full name *" wide><input required autoComplete="name" maxLength={80} value={form.name} onChange={set("name")} placeholder="Your name" /></Field>
      <Field label="Email *"><input required type="email" autoComplete="email" maxLength={120} value={form.email} onChange={set("email")} placeholder="you@example.com" /></Field>
      <Field label="Mobile number *"><input required type="tel" inputMode="tel" autoComplete="tel" maxLength={16} value={form.mobile} onChange={set("mobile")} placeholder="10-digit mobile" /></Field>
    </>}
    <Field label="What do you need help with? *" wide>
      <select required value={form.topic} onChange={set("topic")}>
        <option value="" disabled>Choose a topic</option>
        {TOPICS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </Field>
    <Field label={partner ? "Describe the client's case *" : "Tell us your problem *"} wide>
      <textarea required rows={4} minLength={10} maxLength={2000} value={form.message} onChange={set("message")}
        placeholder={partner ? "For example: salaried, ₹60,000 a month, home loan rejected by two banks for a low score." : "For example: my personal loan was rejected last week and the bank did not say why."} />
    </Field>
    {form.topic === "business" && <Field label="Business name (optional)" wide><input maxLength={120} value={form.company} onChange={set("company")} placeholder="Company or shop name" /></Field>}
    <input className="eq-trap" tabIndex={-1} autoComplete="off" aria-hidden="true" value={form.website} onChange={set("website")} />
    <label className="eq-consent eq-wide">
      <input type="checkbox" required checked={form.consent} onChange={set("consent")} />
      <span><strong>Consent:</strong> {partner ? PARTNER_CONSENT : CONSENT}</span>
    </label>
    {!partner && <p className="eq-safe eq-wide">We reply by email and WhatsApp. Never share an OTP, password or card PIN; 9paisa does not charge any fee to talk to our team.</p>}
    {error && <p className="eq-error eq-wide" role="alert">{error}</p>}
    <button className="mp-button eq-submit eq-wide" disabled={busy}>{busy ? "Sending…" : partner ? "Send to 9paisa" : "Request a callback"}</button>
  </form>;
}

function Sent({ sent }) {
  const link = `${window.location.origin}/marketplace/loan-health?enquiry=${sent.token}`;
  const [copied, setCopied] = useState(false);
  if (sent.kind === "partner") return <div className="eq-done">
    <span className="eq-tick" aria-hidden="true">✓</span>
    <h3>Sent to the 9paisa team</h3>
    <p>Your reference is <strong>{sent.ref}</strong>. Our reply will come to <strong>Help &amp; Support</strong> in your 9paisa account, usually within one working day.</p>
    <a className="mp-button eq-submit" href="/copilot#/support">Open Help &amp; Support</a>
  </div>;
  return <div className="eq-done">
    <span className="eq-tick" aria-hidden="true">✓</span>
    <h3>We have your enquiry</h3>
    <p>Your reference is <strong>{sent.ref}</strong>. We will reply by email and WhatsApp, and may call you, usually within one working day.</p>
    {sent.token && <>
      <p>Every reply also appears on your private link. Save it; anyone with the link can read the reply.</p>
      <div className="eq-link"><input readOnly value={link} onFocus={(e) => e.target.select()} aria-label="Your private enquiry link" />
        <button type="button" onClick={() => navigator.clipboard?.writeText(link).then(() => setCopied(true))}>{copied ? "Copied" : "Copy"}</button></div>
    </>}
  </div>;
}

function Status({ token }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.enquiryStatus(token).then(setData, (e) => setError(e.message)); }, [token]);
  if (error) return <p className="eq-error" role="alert">{error}</p>;
  if (!data) return <p className="eq-muted">Loading your enquiry…</p>;
  return <div className="eq-status">
    <div className="eq-status-head">
      <span>{data.ref} · {when(data.created)}</span>
      <b className={`eq-badge eq-${data.status}`}>{STATUS[data.status] || data.status}</b>
    </div>
    <p className="eq-topic">{data.topic}</p>
    <blockquote>{data.message}</blockquote>
    <h3>Replies from 9paisa</h3>
    {data.replies.length ? data.replies.map((r) => <div key={r.ts} className="eq-reply"><span>{when(r.ts)}</span><p>{r.text}</p></div>)
      : <p className="eq-muted">No written reply yet. Our team will also call or WhatsApp you on the number you gave.</p>}
  </div>;
}

/** The popup. slug: the Loan Health page it opens on (picks the starting topic). */
export default function EnquiryModal({ slug }) {
  const [mode, setMode] = useState(null);           // null, "form" or {token}
  const [sent, setSent] = useState(null);
  const [topic, setTopic] = useState("");
  const [who, setWho] = useState(null);              // the signed-in account's kind: partner or general          // a link's data-topic (the hub's help tracks)
  const box = useRef(null);
  const opener = useRef(null);

  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get("enquiry");
    if (token) setMode({ token });
    const open = () => {
      if (window.location.hash === ENQUIRY_HASH) {
        opener.current = document.activeElement;
        setSent(null);
        setMode("form");
      }
    };
    open();
    const click = (e) => {                           // the same link twice does not change the hash
      const a = e.target.closest?.(`a[href="${ENQUIRY_HASH}"]`);
      if (a) { e.preventDefault(); setTopic(a.dataset.topic || ""); history.replaceState(null, "", ENQUIRY_HASH); open(); }
    };
    window.addEventListener("hashchange", open);
    document.addEventListener("click", click);
    return () => { window.removeEventListener("hashchange", open); document.removeEventListener("click", click); };
  }, []);

  useEffect(() => {
    if (mode === "form" && !who) api.enquiryMe().then(setWho, () => setWho({ kind: "general" }));
  }, [mode, who]);

  useEffect(() => {
    if (!mode) return undefined;
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    box.current?.querySelector("input, select, textarea, button")?.focus();
    const key = (e) => {
      if (e.key === "Escape") close();
      if (e.key === "Tab") {                         // keep focus inside the dialog
        const items = [...box.current.querySelectorAll("input:not(.eq-trap), select, textarea, button, a[href]")].filter((el) => !el.disabled);
        const [first, last] = [items[0], items[items.length - 1]];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", key);
    return () => { document.body.style.overflow = before; document.removeEventListener("keydown", key); };
  }, [mode]);   // eslint-disable-line react-hooks/exhaustive-deps

  function close() {
    const url = new URL(window.location.href);
    url.hash = "";
    url.searchParams.delete("enquiry");
    history.replaceState(null, "", url.pathname + url.search);
    setMode(null);
    opener.current?.focus?.();
  }

  if (!mode) return null;
  const status = typeof mode === "object";
  return <div className="eq-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
    <div className="eq-dialog" role="dialog" aria-modal="true" aria-labelledby="eq-title" ref={box}>
      <button type="button" className="eq-close" onClick={close} aria-label="Close">×</button>
      <p className="eq-eyebrow"><span aria-hidden="true">☏</span> {status ? "Your enquiry" : "Credit Health callback"}</p>
      <h2 id="eq-title">{status ? "Your enquiry with 9paisa" : "Talk to a 9paisa loan expert"}</h2>
      {!status && !sent && <p className="eq-sub">{who?.kind === "partner"
        ? "Send a client's case to the 9paisa team. An expert looks at it and replies with the next steps."
        : "Tell us what is going wrong with your loan or credit. A 9paisa expert will reply by email and WhatsApp and suggest what to do next. Free, with no obligation."}</p>}
      {status ? <Status token={mode.token} /> : sent ? <Sent sent={sent} /> : who ? <Form key={`${topic}-${who.kind}`} slug={slug} topic={topic} who={who} onSent={setSent} /> : <p className="eq-muted">Loading…</p>}
    </div>
  </div>;
}
