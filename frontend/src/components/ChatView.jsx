import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { withoutCites } from "../sources.js";
import { takeAsk } from "../askHandoff.js";
import CaseSheet from "./CaseSheet.jsx";
import DecisionCard from "./DecisionCard.jsx";
import CaseForm from "./CaseForm.jsx";
import ChecklistPanel, { PanelTabs } from "./ChecklistPanel.jsx";
import Composer from "./Composer.jsx";
import Icon from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import NextActionCard from "./NextActionCard.jsx";
import PlacesMap from "./PlacesMap.jsx";
import ResultView from "./ResultView.jsx";
import SupportNote, { useSupportLinks } from "./SupportNote.jsx";
import { LimitCard, OwnKeyFailCard, UsageWarning } from "./Usage.jsx";
import { useVoice } from "../voice/useVoice.js";
import { MicButton, VoiceBar } from "../voice/VoiceControls.jsx";

import { t as tr } from "../i18n.js";
// Composer modes voice can be used in (VOICE_ASSISTANT_PROMPT.md stages 4-5): knowledge-base questions, follow-ups on a
// result, answers to the questionnaire and a whole case description; every spoken figure is read back first.
const VOICE_MODES = ["kb", "ask", "answer", "describe"];

// Suggested follow-ups under a result with a top lender. "Make this a Policy Match" only fits a Conditional Match: a
// Policy Match already is one.
const followUps = (status) => ["Why is this the best fit?", "Why not the other lenders?",
  status === "Strong Match" ? "What could change this result?" : "What would make this a Policy Match?"];
const NEAR_BOTTOM = 80;

function useCopy() {
  const [done, setDone] = useState(false);
  const copy = (text) => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); });
  return [done, copy];
}

function Thinking({ label, steps }) {
  return (
    <div className="msg assistant enter">
      <span className="logo" aria-hidden="true"></span>
      <div className="msg-body">
        <p className="thinking" role="status"><span className="dots"><i /><i /><i /></span>{label}</p>
        {steps?.length > 0 && (
          <ol className="stages">{steps.map((s, i) => (
            <li key={i} className={i === steps.length - 1 ? "now" : "done"}>
              {i === steps.length - 1 ? <span className="spinner" /> : <Icon name="check" size={14} />}{s}
            </li>
          ))}</ol>
        )}
      </div>
    </div>
  );
}

function Stages({ stages }) {
  return (
    <ol className="stages" role="status" aria-live="polite">
      {stages.map((s, i) => (
        <li key={i} className={s.done ? "done" : "now"}>
          {s.done ? <Icon name="check" size={14} /> : <span className="spinner" />}{s.text}{!s.done && "…"}
        </li>
      ))}
    </ol>
  );
}

const IMG_RE = /\.(png|jpe?g|webp|gif|bmp)$/i;
const isImg = (a) => a.kind === "image" || (!a.kind && IMG_RE.test(a.name || a.title || ""));
const fileUrl = (id) => `/api/attachments/${encodeURIComponent(id)}/file`;

// Full-size view of an attached image, like clicking an image in a chat app.
function ImageViewer({ id, name, onClose }) {
  const ref = useRef(null);
  useEffect(() => { const d = ref.current; d?.showModal(); return () => d?.close(); }, []);
  return (
    <dialog ref={ref} className="img-viewer" onClose={onClose} onCancel={onClose} aria-label={name}
            onClick={(e) => { if (e.target === ref.current) onClose(); }}>
      <button className="icon-btn img-viewer-close" aria-label={tr("Close")} onClick={onClose}><Icon name="x" /></button>
      <img src={fileUrl(id)} alt={name} />
      <p className="img-viewer-name">{name}</p>
    </dialog>
  );
}

function SentFiles({ files }) {
  const [open, setOpen] = useState(null);
  const [broken, setBroken] = useState({});
  const images = files.filter((a) => isImg(a) && a.id && !broken[a.id]);
  const others = files.filter((a) => !images.includes(a));
  return (
    <>
      {images.length > 0 && (
        <div className={`sent-images n${Math.min(images.length, 3)}`}>
          {images.map((a) => (
            <button key={a.id} type="button" className="sent-image" onClick={() => setOpen(a)} aria-label={`View ${a.name}`}>
              <img src={fileUrl(a.id)} alt={a.name} loading="lazy" onError={() => setBroken((b) => ({ ...b, [a.id]: true }))} />
            </button>
          ))}
        </div>
      )}
      {others.length > 0 && (
        <ul className="sent-files">{others.map((a, i) => <li key={a.id || i}><Icon name={isImg(a) ? "image" : "file"} size={14} />{a.name}</li>)}</ul>
      )}
      {open && <ImageViewer id={open.id} name={open.name} onClose={() => setOpen(null)} />}
    </>
  );
}

function SourceDialog({ src, isAdmin, onClose }) {
  const ref = useRef(null);
  useEffect(() => { const d = ref.current; d?.showModal(); return () => d?.close(); }, []);
  return (
    <dialog ref={ref} className="dialog wide" onClose={onClose} onCancel={onClose} aria-labelledby="src-title">
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id="src-title" title={src.source}><Icon name="file" size={18} /> {srcTitle(src)}</h2>
          <button className="icon-btn" aria-label={tr("Close")} onClick={onClose}><Icon name="x" /></button>
        </div>
        <p className="hint">
          {[src.ref, srcWhere(src), src.version ? `Version ${src.version}` : "", src.edition ? `Edition: ${src.edition}` : "",
            src.older_edition ? "Older edition" : "", ...(src.warnings || []), src.title ? src.source : ""].filter(Boolean).join(" · ")}
        </p>
        {src.attachment && src.kind === "image" && src.attachment_id && (
          <img className="src-image" src={fileUrl(src.attachment_id)} alt={src.title} />
        )}
        <p className="hint">{src.attachment ? (src.kind === "image" ? "What was read from your image:" : "Text read from your file:")
          : "The passage the answer was based on:"}</p>
        <blockquote className="excerpt">{src.excerpt || "No excerpt available."}</blockquote>
        {isAdmin && src.primary && !src.attachment && (
          <a className="btn btn-ghost btn-sm" href={api.kbDownloadUrl(src.source)} download>{tr("Download the document")}</a>
        )}
      </div>
    </dialog>
  );
}

const srcTitle = (s) => s.title || s.source.split("/").pop();
const srcWhere = (s) => s.location || s.section || "";

// Where a source stands (decided by the app): Internal knowledge base, Official site, Public site, Estimated by the app.
const LABEL_HINT = { Internal: "9paisa knowledge base", Official: "Regulator or the lender's own website",
                     Public: "Other website: verify on the official site", Estimated: "Calculated by the app: indicative" };
function SourceLabel({ label }) {
  if (!label) return null;
  return <small className={`src-label l-${label.toLowerCase()}`} title={LABEL_HINT[label] || ""}>{label}</small>;
}

function Sources({ sources, isAdmin }) {
  const [open, setOpen] = useState(null);
  const [all, setAll] = useState(false);
  if (!sources?.length) return null;
  const shown = all ? sources : sources.slice(0, 4);
  return (
    <div className="sources-block">
      <h4>{tr("Sources")}</h4>
      <div className="source-cards">
        {shown.map((s, i) => s.basis || (s.app && !isAdmin) ? (
          <div key={i} className="source-card static">
            <Icon name={s.app ? "pulse" : "book"} size={16} />
            <span><b>{s.title}</b><small>{s.location}</small><SourceLabel label={s.label} /></span>
          </div>
        ) : s.web && /^https?:\/\//.test(s.url || "") ? (
          <a key={i} className="source-card" href={s.url} target="_blank" rel="noopener noreferrer nofollow" title={s.url}>
            <span className="cite-num" aria-label={`Source ${s.ref}`}>{s.ref}</span>
            <span><b>{s.title}</b><small>{s.location}</small><SourceLabel label={s.label} /></span>
          </a>
        ) : (
          <button key={i} className="source-card" onClick={() => setOpen(s)} title={`${s.source || s.title}${srcWhere(s) ? ` · ${srcWhere(s)}` : ""}`}>
            {s.attachment && s.kind === "image" && s.attachment_id
              ? <img className="source-thumb" src={fileUrl(s.attachment_id)} alt="" />
              : s.ref ? <span className="cite-num" aria-label={`Source ${s.ref}`}>{s.ref}</span> : <Icon name="file" size={16} />}
            <span><b>{srcTitle(s)}</b>{srcWhere(s) && <small>{srcWhere(s)}</small>}
              {(s.edition || s.older_edition || s.warnings?.length > 0) && (
                <small className="src-flags">
                  {s.edition && <span>{s.edition}</span>}
                  {s.older_edition && <span className="warn">older edition</span>}
                  {(s.warnings || []).map((w) => <span key={w} className="warn">{w}</span>)}
                </small>
              )}<SourceLabel label={s.label} /></span>
          </button>
        ))}
        {sources.length > 4 && !all && <button className="source-more" onClick={() => setAll(true)}>+{sources.length - 4} more</button>}
      </div>
      {open && <SourceDialog src={open} isAdmin={isAdmin} onClose={() => setOpen(null)} />}
    </div>
  );
}

const REPORT_REASONS = [["misleading", "Misleading or wrong"], ["irrelevant", "Not relevant"], ["offensive", "Offensive"], ["other", "Something else"]];

// A sponsored card under an answer, like a chat app's ads: clearly labelled, separate from the answer, with
// Hide / Why this ad / Report. Ads are chosen by the server after the answer and never affect it.
function SponsoredCard({ ad }) {
  const [menu, setMenu] = useState(false);
  const [view, setView] = useState("card");          // card | why | report | hidden | reported
  const menuRef = useRef(null);
  useEffect(() => {
    if (!menu) return;
    const h = (e) => { if (!menuRef.current?.contains(e.target)) setMenu(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [menu]);
  const hide = () => { setMenu(false); setView("hidden"); api.adHide(ad.id).catch(() => {}); };
  const report = (reason) => { setView("reported"); api.adReport(ad.id, reason).catch(() => {}); };

  if (view === "hidden" || view === "reported") {
    return <p className="ad-note">{view === "hidden" ? "Ad hidden. You won't see it again." : "Thanks. The ad was reported and hidden."}</p>;
  }
  return (
    <aside className="ad-block" aria-label="Sponsored">
      <p className="ad-lead">This might also interest you.</p>
      <div className="ad-card">
        <a className="ad-main" href={ad.click_url} target="_blank" rel="noopener noreferrer sponsored">
          {ad.image_url && <img className="ad-img" src={ad.image_url} alt="" loading="lazy" />}
          <span className="ad-text">
            <span className="ad-who"><span className="ad-logo" aria-hidden="true">{ad.advertiser.slice(0, 1).toUpperCase()}</span>{ad.advertiser}</span>
            <b className="ad-title">{ad.title}</b>
            {ad.body && <span className="ad-body">{ad.body}</span>}
            {(ad.cta || ad.domain) && <span className="ad-cta">{ad.cta || "Learn more"}{ad.domain && <span className="muted"> · {ad.domain}</span>}</span>}
          </span>
        </a>
        <div className="ad-side" ref={menuRef}>
          <span className="ad-badge">Ad</span>
          <button type="button" className="icon-btn subtle" aria-label="Ad options" aria-haspopup="menu" aria-expanded={menu}
                  onClick={() => setMenu((x) => !x)}><Icon name="more" size={16} /></button>
          {menu && (
            <div className="menu ad-menu" role="menu">
              <button role="menuitem" onClick={hide}><Icon name="x" />Hide this ad</button>
              <button role="menuitem" onClick={() => { setMenu(false); setView("why"); }}><Icon name="spark" />Why am I seeing this?</button>
              <button role="menuitem" onClick={() => { setMenu(false); setView("report"); }}><Icon name="alert" />Report ad</button>
            </div>
          )}
        </div>
      </div>
      {view === "why" && (
        <p className="ad-why">{ad.why} <button className="link small" onClick={() => setView("card")}>{tr("Close")}</button></p>
      )}
      {view === "report" && (
        <div className="ad-why" role="group" aria-label="Report this ad">
          <span>What's wrong with this ad?</span>
          <div className="chips">
            {REPORT_REASONS.map(([k, l]) => <button key={k} className="chip" onClick={() => report(k)}>{l}</button>)}
            <button className="link small" onClick={() => setView("card")}>{tr("Cancel")}</button>
          </div>
        </div>
      )}
    </aside>
  );
}

// The answer's checks in one quiet line under it, instead of a stack of cards: the verification status
// (AI_ENGINE=on, app/intelligence/validator.py), the confidence (app/rag/live_check.py), figures that could not be
// matched, and the state's notice. Green and silent when all is well; amber or red with "Details" when not.
const STATUS_SHORT = { "Verified": "Verified", "Conditional / Requires Confirmation": "Needs confirmation",
                       "Insufficient Evidence": "Some figures unconfirmed", "Not Verified": "Not verified" };
const CONF_SHORT = { high: "High confidence", medium: "Medium confidence", low: "Low confidence" };

export function AnswerChecks({ v, c, unsupported, notice, isAdmin }) {
  const status = v?.status || "";
  const level = c?.level || "";
  const reasons = [
    ...(status && status !== "Verified" ? v.reasons || [] : []),
    ...(level && level !== "high" ? c.reasons || [] : []),
    ...(c?.corrected ? ["An unsupported statement was removed."] : []),
    ...(!c && unsupported?.length ? [`Could not be matched to the sources: ${unsupported.join(", ")}. ${isAdmin
      ? "Open the sources to confirm the exact figures." : "Confirm the exact figures with the lender or RM."}`] : []),
    ...(notice ? [notice] : []),
  ];
  const unique = [...new Set(reasons)];
  const bad = level === "low" || status === "Not Verified";
  const tone = bad ? "bad" : unique.length || level === "medium" || (status && status !== "Verified") ? "warn" : "ok";
  const [open, setOpen] = useState(bad);
  const label = [STATUS_SHORT[status] || status, CONF_SHORT[level]].filter(Boolean).join(" · ") ||
    (unique.length ? "Check before use" : "");
  if (!label) return null;
  const why = tone === "ok" ? (status === "Verified" ? "every statement was checked against the sources"
    : "every fact was checked against the documents") : "";
  return (
    <div className={`answer-checks ${tone}`} role="note">
      <div className="answer-checks-line">
        <Icon name={tone === "ok" ? "check" : "alert"} size={14} />
        <b>{label}</b>{why && <span>{why}</span>}
        {unique.length > 0 && (
          <button type="button" className="link small" aria-expanded={open} onClick={() => setOpen((x) => !x)}>
            {open ? "Hide details" : "Details"}</button>)}
      </div>
      {open && unique.length > 0 && <ul>{unique.map((r) => <li key={r}>{r}</li>)}</ul>}
    </div>
  );
}

// Same codes as app/services/feedback.py (the server checks them).
const FEEDBACK_REASONS = [
  ["wrong_figure", "Wrong figure"], ["wrong_contact", "Wrong contact"], ["outdated", "Outdated"],
  ["wrong_lender", "Wrong lender or product"], ["not_found_but_exists", "Said not found, but it exists"],
  ["incomplete", "Incomplete"], ["other", "Something else"],
];

// After a thumbs-down: what was wrong, so an admin can check the answer against its sources and fix the cause.
function FeedbackReasons({ onSend, onSkip }) {
  const [reason, setReason] = useState(null);
  const [comment, setComment] = useState("");
  return (
    <div className="feedback-why" role="group" aria-label={tr("What was wrong with this answer?")}>
      <span>{tr("What was wrong?")}</span>
      <div className="chips">
        {FEEDBACK_REASONS.map(([k, l]) => (
          <button key={k} className={`chip${reason === k ? " on" : ""}`} aria-pressed={reason === k} onClick={() => setReason(k)}>{l}</button>
        ))}
      </div>
      {reason && (
        <form className="feedback-comment" onSubmit={(e) => { e.preventDefault(); onSend(reason, comment.trim()); }}>
          <input type="text" maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} autoFocus
                 placeholder={tr("Optional: the correct value, or where you saw it")} aria-label={tr("Details")} />
          <button className="btn btn-primary btn-sm">{tr("Send")}</button>
        </form>
      )}
      <button className="link small" onClick={onSkip}>{tr("Skip")}</button>
    </div>
  );
}

// Sources and their markers are for admins only, except public web pages (../sources.js)
const userText = withoutCites;

const ERROR_TITLES = {
  RATE_LIMITED: "The AI service is busy right now.",
  TEMPORARY_SERVICE_FAILURE: "A service did not respond.",
  REQUEST_TOO_LARGE: "This question is too large for the AI service.",
  ANSWER_CUT_OFF: "The answer was cut off.",
};

/** Next steps for this answer's state (server-chosen): send it now, or put it in the composer to complete. */
function Suggestions({ items, disabled, onPick }) {
  return (
    <div className="chips subtle suggestions" role="group" aria-label={tr("Suggested next steps")}>
      {items.map((a) => (
        <button key={a.label} type="button" className={`chip${a.send ? "" : " ghost"}`} disabled={disabled}
                onClick={() => onPick(a)}>{a.label}</button>
      ))}
    </div>
  );
}

/** "Show more bankers": the rest of the app's banker ranking under the answer, a page at a time (no AI call).
 *  search: the state's more_bankers; loaded: the message's moreBankers ({rows, next, remaining}). */
function MoreBankers({ search, loaded, onMore }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const rows = loaded?.rows || [];
  const remaining = loaded ? (loaded.next == null ? 0 : loaded.remaining - loaded.next) : search.remaining;
  const more = async () => {
    setLoading(true); setError("");
    try { await onMore(); } catch (err) { setError(err.message); } finally { setLoading(false); }
  };
  return (
    <div className="more-bankers">
      {rows.length > 0 && (
        <div className="md-table">
          <table>
            <thead><tr><th>#</th><th>{tr("Lender")}</th><th>{tr("Banker / RM")}</th><th>{tr("Phone")}</th><th>{tr("Type of loan")}</th><th>{tr("Last listed")}</th><th>{tr("Note")}</th></tr></thead>
            <tbody>
              {rows.map((b, i) => (
                <tr key={`${b.lender}|${b.name}|${b.phone}`}>
                  <td>{(search.shown || 0) + i + 1}</td><td>{b.lender}</td>
                  <td>{b.name}{b.designation ? ` (${b.designation})` : ""}</td>
                  <td><a href={`tel:${b.phone.replace(/[^\d+]/g, "")}`}>{b.phone}</a></td>
                  <td>{b.loan_type || "Not stated"}</td><td>{b.listed || "—"}</td>
                  <td>{[b.branch, ...(b.notes || [])].filter(Boolean).join("; ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {remaining > 0 && (
        <button type="button" className="btn btn-ghost btn-sm" disabled={loading} onClick={more}>
          <Icon name="chevron" size={14} />
          {loading ? "Loading…" : `Show more bankers (${remaining} more)`}
        </button>
      )}
      {rows.length > 0 && remaining === 0 && <p className="ad-note">All {(search.shown || 0) + rows.length} matched bankers shown.</p>}
      {error && <p className="verify-note" role="alert"><Icon name="alert" size={15} /><span>{error}</span></p>}
    </div>
  );
}

function LoanContactOptions({ question, products, bankerHandoff, onAskSupport }) {
  const [contact, setContact] = useState(null);
  useEffect(() => {
    let current = true;
    setContact(null);
    api.loanContact(products.length || bankerHandoff ? "" : question, products, bankerHandoff).then((result) => {
      if (current) setContact(result);
    }).catch(() => {});
    return () => { current = false; };
  }, [question, products, bankerHandoff]);
  if (!contact) return null;
  return (
    <aside className="kb-gap-help" aria-label={tr("Loan contacts")}>
      {contact.partner_phone && (
        <p><a href={`tel:${contact.partner_phone}`}>
          {tr("9paisa partner")} · {tr(contact.product)} · {contact.partner_phone}
        </a></p>
      )}
      <div className="kb-gap-actions">
        {contact.customer_care && (
          <a className="btn btn-ghost btn-sm" href={`tel:${contact.customer_care}`}>
            {tr("Customer care")} · {contact.customer_care}
          </a>
        )}
        {onAskSupport
          ? <button className="btn btn-ghost btn-sm" type="button" onClick={onAskSupport}>{tr("Help & Support")}</button>
          : <a className="btn btn-ghost btn-sm" href="#/support">{tr("Help & Support")}</a>}
      </div>
    </aside>
  );
}

const EMPTY_LOAN_PRODUCTS = [];

const AnswerMessage = memo(function AnswerMessage({ m, isLast, busy, isAdmin, actions, supportLink, loanQuestion }) {
  const [copied, copy] = useCopy();
  const [askWhy, setAskWhy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [pdfError, setPdfError] = useState("");
  const rateDown = () => { setAskWhy(m.feedback !== "down"); actions.rate(m.id, "down"); };
  // Admins: each [S#] in the answer opens the passage it cites (users never see knowledge-base sources).
  const [citeSrc, setCiteSrc] = useState(null);
  const citable = isAdmin && !m.streaming && (m.sources || []).some((s) => s.ref && !s.web && !s.attachment);
  const openCite = useCallback((ref) => setCiteSrc((m.sources || []).find((s) => s.ref === ref) || null), [m.sources]);
  const thinking = m.streaming && !m.text && !m.decision;
  const text = isAdmin ? m.text : userText(m.text);
  const sources = isAdmin ? m.sources : (m.sources || []).filter((s) => s.web && !s.attachment);   // public pages only
  return (
    <div className={`msg assistant kind-answer${Date.now() - (m.ts || 0) < 4000 ? " enter" : ""}`}>
      <span className={`logo${m.streaming ? " live" : ""}`} aria-hidden="true"></span>
      <div className="msg-body">
        {thinking && !m.stages?.length && <p className="thinking" role="status"><span className="dots"><i /><i /><i /></span>{tr("Thinking")}</p>}
        {thinking && m.stages?.length > 0 && <Stages stages={m.stages} />}
        {m.decision && (
          <DecisionCard card={m.decision} disabled={!!busy || !isLast}
                        onAsk={!m.error ? (a) => actions.suggest(a, m.mode) : null}
                        onSupport={m.id && actions.askSupport && !supportLink ? () => actions.askSupport(m.id) : null} />
        )}
        {m.decision && m.streaming && !m.text && m.stages?.length > 0 && <Stages stages={m.stages} />}
        {(m.places?.places?.length > 0 || m.places?.missing?.length > 0) && <PlacesMap places={m.places} />}
        {text && <Markdown text={text} streaming={m.streaming} onCite={citable ? openCite : null} />}
        {loanQuestion != null && !m.decision?.general && text && !m.streaming && !m.error && !m.limit && !m.stopped && !m.interrupted && (
          <LoanContactOptions question={loanQuestion} products={m.state?.loan_products || EMPTY_LOAN_PRODUCTS}
                              bankerHandoff={m.state?.state === "BANKER_CONTACT_HANDOFF"}
                              onAskSupport={m.id && actions.askSupport && !supportLink ? () => actions.askSupport(m.id) : null} />
        )}
        {citeSrc && <SourceDialog src={citeSrc} isAdmin={isAdmin} onClose={() => setCiteSrc(null)} />}
        {m.streaming && m.checking && (
          <p className="thinking" role="status"><span className="dots"><i /><i /><i /></span>{typeof m.checking === "string" ? m.checking : "Double-checking figures against the sources"}</p>
        )}
        {m.stopped && <p className="msg-flag">{tr("Stopped")}</p>}

        {m.limit && (m.limit.code === "byok_failed"
          ? <OwnKeyFailCard fail={m.limit} busy={!!busy} onUsePlan={() => actions.retryOnPlan(m.id)} />
          : <LimitCard limit={m.limit} />)}
        {m.error && !m.limit && (
          <div className="msg-alert" role="alert">
            <Icon name="alert" size={18} />
            <div><b>{ERROR_TITLES[m.errorState] || "Something went wrong."}</b><p>{m.error}</p>
              {m.errorState !== "REQUEST_TOO_LARGE" && (          // the same question would fail the same way
                <button className="btn btn-ghost btn-sm" disabled={!!busy} onClick={() => actions.retry(m.id)}>
                  <Icon name="refresh" size={14} />{tr("Try again")}</button>)}</div>
          </div>
        )}
        {m.interrupted && (
          <div className="msg-alert" role="alert">
            <Icon name="alert" size={18} />
            <div><b>{tr("Connection interrupted.")}</b><p>{tr("The response may be incomplete.")}</p>
              <div className="row-gap">
                <button className="btn btn-ghost btn-sm" disabled={!!busy} onClick={() => actions.resume(m.id)}><Icon name="play" size={14} />{tr("Continue")}</button>
                <button className="btn btn-ghost btn-sm" disabled={!!busy} onClick={() => actions.retry(m.id)}><Icon name="refresh" size={14} />{tr("Retry")}</button>
              </div></div>
          </div>
        )}

        {!m.streaming && (
          <AnswerChecks v={m.state?.verification} c={m.confidence} unsupported={m.verification?.unsupported}
                        notice={m.state?.notice} isAdmin={isAdmin} />
        )}
        {!m.streaming && !m.error && m.state?.state === "KNOWLEDGE_BASE_GAP" && actions.askSupport && !supportLink && (
          <div className="kb-gap-help">
            <p>{tr("Need this answer? Our support team can find it for you.")}</p>
            <div className="kb-gap-actions">
              <button className="btn btn-primary btn-sm" onClick={() => actions.askSupport(m.id)}>
                <Icon name="chat" size={15} />{tr("Chat with support")}</button>
              <a className="btn btn-ghost btn-sm" href="#/support">{tr("Help & Support")}</a>
            </div>
          </div>
        )}
        {!m.streaming && !m.error && m.state?.retry && (
          <button className="btn btn-ghost btn-sm state-retry" disabled={!!busy} onClick={() => actions.retry(m.id)}>
            <Icon name="refresh" size={14} />{tr("Try again")}</button>
        )}
        {!m.streaming && !m.error && m.state?.more_bankers && (
          <MoreBankers search={m.state.more_bankers} loaded={m.moreBankers} onMore={() => actions.moreBankers(m.id)} />
        )}
        {!m.streaming && !m.error && m.nextAction && (
          <NextActionCard n={m.nextAction} disabled={!!busy || !isLast}
                          onAnswer={(text) => actions.suggest({ label: "", text, send: false }, m.mode)} />
        )}
        {!m.streaming && <Sources sources={sources} isAdmin={isAdmin} />}
        {!m.streaming && !m.error && isLast && m.state?.actions?.length > 0 && (
          <Suggestions items={m.state.actions} disabled={!!busy} onPick={(a) => actions.suggest(a, m.mode)} />
        )}
        {!m.streaming && !m.error && isLast && actions.openTypedChecklist && (
          // a typed customer profile (the loan case in the chip): its checklist in the tab beside the chat
          <p className="cl-open"><button type="button" className="link" onClick={actions.openTypedChecklist}>
            <Icon name="checks" size={15} />{tr("Open the 21-point checklist for this case")}</button></p>
        )}

        {!m.streaming && !m.error && m.text && (
          <div className={`msg-actions${isLast ? " show" : ""}`}>
            <button className={`icon-btn subtle${m.feedback === "up" ? " on" : ""}`} aria-pressed={m.feedback === "up"}
                    aria-label={tr("Good response")} title={tr("Good response")} onClick={() => { setAskWhy(false); actions.rate(m.id, "up"); }}><Icon name="up" size={16} /></button>
            <button className={`icon-btn subtle${m.feedback === "down" ? " on" : ""}`} aria-pressed={m.feedback === "down"}
                    aria-label={tr("Bad response")} title={tr("Bad response")} onClick={rateDown}><Icon name="down" size={16} /></button>
            {m.replyTo && (
              <button className="icon-btn subtle" aria-label={tr("Regenerate")} title={tr("Regenerate")} disabled={!!busy}
                      onClick={() => actions.regenerate(m.id)}><Icon name="refresh" size={16} /></button>
            )}
            <button className="icon-btn subtle" aria-label={copied ? "Copied" : "Copy"} title={copied ? "Copied" : "Copy"}
                    onClick={() => copy(text)}><Icon name={copied ? "check" : "copy"} size={16} /></button>
            {actions.downloadPdf && (
              <button className="icon-btn subtle" aria-label={saving ? tr("Preparing PDF…") : tr("Download as PDF report")}
                      title={saving ? tr("Preparing PDF…") : tr("Download as PDF report")} disabled={saving}
                      onClick={async () => {
                        setSaving(true); setPdfError("");
                        try { await actions.downloadPdf(m.id); } catch (e) { setPdfError(e.message || "Could not prepare the PDF."); }
                        finally { setSaving(false); }
                      }}><Icon name="download" size={16} /></button>
            )}
            {actions.askSupport && (
              <button className="icon-btn subtle" aria-label={tr("Ask support about this answer")} title={tr("Ask support about this answer")}
                      onClick={() => actions.askSupport(m.id)}><Icon name="chat" size={16} /></button>
            )}
          </div>
        )}
        {pdfError && <p className="msg-flag" role="alert">{pdfError}</p>}
        {askWhy && m.feedback === "down" && (
          <FeedbackReasons onSkip={() => setAskWhy(false)}
                           onSend={(reason, comment) => { setAskWhy(false); actions.explain(m.id, reason, comment); }} />
        )}
        {m.feedbackReason && m.feedback === "down" && !askWhy && (
          <p className="ad-note">Thanks. An admin will check this answer against its sources.
            {actions.askSupport && !supportLink && <> Need a reply? <button className="link small" onClick={() => actions.askSupport(m.id)}>{tr("Ask support about this answer")}</button></>}</p>
        )}
        {!m.streaming && <SupportNote link={supportLink} />}
        {!m.streaming && !m.error && m.ad && <SponsoredCard ad={m.ad} />}
      </div>
    </div>
  );
});

// A tick-several question (the business loans' documents): tick the options, then Done sends them as one answer.
// "None of these" clears the others, and ticking another clears it.
const NONE_OPTION = "None of these";
function MultiChips({ options, onDone }) {
  const [picked, setPicked] = useState([]);
  const toggle = (o) => setPicked((p) => {
    if (p.includes(o)) return p.filter((x) => x !== o);
    return o === NONE_OPTION ? [o] : [...p.filter((x) => x !== NONE_OPTION), o];
  });
  return (
    <div className="chips" role="group" aria-label={tr("Tick the ones that apply")}>
      {options.map((o) => (
        <button key={o} className={`chip${picked.includes(o) ? " on" : ""}`} aria-pressed={picked.includes(o)}
                onClick={() => toggle(o)}>{picked.includes(o) && <Icon name="check" size={14} />}{o}</button>
      ))}
      <button className="chip primary" disabled={!picked.length}
              onClick={() => onDone(options.filter((o) => picked.includes(o)).join(", "))}>
        Done{picked.length ? ` (${picked.length})` : ""}
      </button>
    </div>
  );
}

// Every question is required (none can be skipped); the tag says why it is asked.
function QuestionActions({ question, canGoBack, onChoose, onBack }) {
  return (
    <div className="q-actions">
      <span className="req">{question.required_note || tr("Required")}</span>
      {question.options && question.kind === "multi" && <MultiChips key={question.key} options={question.options} onDone={onChoose} />}
      {question.options && question.kind !== "multi" && (
        <div className="chips" role="group" aria-label={tr("Options")}>
          {question.options.map((o, i) => (            // the shown words (MULTILINGUAL); the value sent is the option
            <button key={o} className="chip" onClick={() => onChoose(o)}>{question.option_labels?.[i] || o}</button>
          ))}
        </div>
      )}
      {!question.options && question.quick?.length > 0 && (
        // a typed answer, or one tap for "Do Not Know" (the 21-point checklist's number questions)
        <div className="chips" role="group" aria-label={tr("Quick answers")}>
          {question.quick.map((o, i) => (
            <button key={o} className="chip" onClick={() => onChoose(o)}>{question.quick_labels?.[i] || o}</button>
          ))}
        </div>
      )}
      {canGoBack && (
        <div className="chips subtle">
          <button className="chip ghost" onClick={onBack}><Icon name="back" size={14} />{tr("Back")}</button>
        </div>
      )}
    </div>
  );
}

/** A sent question: Copy, and Edit when it can be edited (questions after intake answers or a recommendation can't). */
function UserMessage({ m, editable, hasLater, busy, onEdit }) {
  const [draft, setDraft] = useState(null);           // the text being edited, null when not editing
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [copied, setCopied] = useState(false);
  const root = useRef(null);
  const box = useRef(null);
  const editBtn = useRef(null);
  const editing = draft !== null;
  useEffect(() => {
    if (!editing) return;
    box.current?.focus();
    box.current?.setSelectionRange(box.current.value.length, box.current.value.length);
    root.current?.scrollIntoView({ block: "nearest" });
  }, [editing]);
  useLayoutEffect(() => {                                // the box grows with the text
    const el = box.current;
    if (el) { el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; }
  }, [draft]);
  const cancel = () => { setDraft(null); setError(""); requestAnimationFrame(() => editBtn.current?.focus()); };
  const clean = (draft || "").trim();
  const ready = editing && !!clean && clean !== m.text.trim() && !busy && !saving;
  async function submit() {
    if (!ready) return;
    setSaving(true); setError("");
    try {
      await onEdit(m.id, clean, () => {
        setDraft(null);
        requestAnimationFrame(() => root.current?.scrollIntoView({ block: "start", behavior: "smooth" }));
      });
    } catch (e) { setError(e.message || "That did not work. Try again."); }
    finally { setSaving(false); }
  }
  function copy() {
    navigator.clipboard?.writeText(m.text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }).catch(() => {});
  }
  return (
    <div ref={root} className={`msg user${editing ? " editing" : ""}${Date.now() - (m.ts || 0) < 4000 ? " enter" : ""}`}>
      <div className="user-col">
        {m.attachments?.length > 0 && <SentFiles files={m.attachments} />}
        {editing ? (
          <form className="q-edit" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <label className="sr-only" htmlFor={`q-edit-${m.id}`}>{tr("Edit your question")}</label>
            <textarea id={`q-edit-${m.id}`} ref={box} rows={1} value={draft} disabled={saving}
                      onChange={(e) => setDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Escape") { e.preventDefault(); cancel(); }
                        else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit(); }
                      }} />
            {hasLater && <p className="q-edit-note">{tr("Later messages in this chat will be replaced.")}</p>}
            {error && <p className="err" role="alert">{error}</p>}
            <div className="q-edit-bar">
              <button type="button" className="btn btn-ghost btn-sm" disabled={saving} onClick={cancel}>{tr("Cancel")}</button>
              <button type="submit" className="btn btn-primary btn-sm" disabled={!ready}>{saving ? "Sending…" : "Send"}</button>
            </div>
          </form>
        ) : (
          <>
            <div className={`bubble${m.skipped ? " skipped" : ""}`}>{m.text}</div>
            {m.text && (
              <div className="msg-actions user-actions">
                <button className="icon-btn subtle" aria-label={copied ? "Copied" : "Copy question"} title={copied ? "Copied" : "Copy"}
                        onClick={copy}><Icon name={copied ? "check" : "copy"} size={16} /></button>
                {editable && (
                  <button ref={editBtn} className="icon-btn subtle" aria-label={tr("Edit question")} title={tr("Edit")} disabled={!!busy}
                          onClick={() => { setDraft(m.text); setError(""); }}><Icon name="edit" size={16} /></button>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// "Open the checklist (14 of 18 met, 2 details needed)": the top lender's counts from the result (LOAN_CHECKLIST=on)
function checklistLink(brief) {
  const s = brief?.summary;
  if (!s) return "Open the 21-point checklist for this case";
  const n = brief.asks?.length || 0;
  return `Open the checklist (${s.met} of ${s.applicable} met${n ? `, ${n} detail${n === 1 ? "" : "s"} needed` : ""})`;
}

function Message({ m, active, c, last, onSuggest, isAdmin, actions, supportLink, editable, hasLater, loanQuestion }) {
  if (m.role === "user") {
    return <UserMessage m={m} editable={editable && !!actions.editQuestion} hasLater={hasLater} busy={c.busy} onEdit={actions.editQuestion} />;
  }
  if (m.kind === "answer") {
    return <AnswerMessage m={m} isLast={last} busy={c.busy} isAdmin={isAdmin} actions={actions} supportLink={supportLink}
                          loanQuestion={loanQuestion} />;
  }
  // A recommendation card or an error (not a plan-limit card) can be sent to support too.
  const askable = m.id && actions.askSupport && (m.kind === "result" || (m.kind === "error" && !m.limit && !m.check));
  return (
    <div className={`msg assistant kind-${m.kind}${Date.now() - (m.ts || 0) < 4000 ? " enter" : ""}`}>
      <span className="logo" aria-hidden="true"></span>
      <div className="msg-body">
        {m.kind === "result" ? <ResultView result={m.result} isAdmin={isAdmin}
                                           onAsk={last && !c.busy && c.resultCurrent ? (a) => onSuggest(a.text) : null} /> :
         m.kind === "question" ? <>
           {m.heading && <p className="q-heading">{m.heading}</p>}
           <p className="q-text">{m.text}</p>
           {m.detail?.length > 0 && <ul className="q-detail">{m.detail.map((d) => <li key={d}>{d}</li>)}</ul>}
         </> :
         m.kind === "error" && m.limit ? (m.limit.code === "byok_failed" ? <OwnKeyFailCard fail={m.limit} /> : <LimitCard limit={m.limit} />) :
         m.kind === "error" ? (
           <div className="msg-alert" role="alert"><Icon name="alert" size={18} /><div>
             <b>{m.check ? (m.confirm ? "Please check this answer." : "This answer needs a change.") : "Something went wrong."}</b>
             <p>{m.text}</p>
             {m.confirm && last && c.view.question?.key === m.confirm.key && (
               <div className="chips subtle">
                 <button className="chip" disabled={!!c.busy} onClick={() => c.confirm(m.confirm.value)}>Yes, {m.confirm.value} is correct</button>
               </div>
             )}
           </div></div>
         ) : <Markdown text={m.text} />}
        {active && <QuestionActions question={c.view.question} canGoBack={c.canGoBack}
                                    onChoose={(o) => c.choose(o)} onBack={c.back} />}
        {m.kind === "result" && last && !c.busy && c.resultCurrent && m.result.top_lender && (
          <div className="chips subtle">
            {followUps(m.result.status).map((s) => <button key={s} className="chip" onClick={() => onSuggest(s)}>{s}</button>)}
          </div>
        )}
        {m.kind === "result" && last && actions.openChecklist && (
          <p className="cl-open"><button type="button" className="link" onClick={actions.openChecklist}>
            <Icon name="checks" size={15} />{checklistLink(m.result.checklist)}</button></p>
        )}
        {askable && (supportLink ? <SupportNote link={supportLink} /> : (
          <div className="msg-actions show">
            <button className="btn btn-ghost btn-sm" onClick={() => actions.askSupport(m.id)}>
              <Icon name="chat" size={15} />{m.kind === "result" ? "Ask support about this result" : "Report this error to support"}</button>
          </div>
        ))}
      </div>
    </div>
  );
}

function TopMenu({ conv, onRename, onPin, onArchive, onDelete, onSheet, onChecklist, checklistCount }) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    const h = (e) => { if (!ref.current?.contains(e.target)) { setOpen(false); setConfirm(false); } };
    const k = (e) => { if (e.key === "Escape") { setOpen(false); setConfirm(false); } };
    document.addEventListener("mousedown", h); document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [open]);
  const run = (fn) => () => { setOpen(false); fn(); };
  return (
    <div className="top-menu" ref={ref}>
      <button className="icon-btn" aria-label={tr("Chat options")} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Icon name="more" size={20} />
      </button>
      {open && (
        <div className="menu down" role="menu">
          <button role="menuitem" onClick={run(onSheet)}><Icon name="sheet" />{tr("Case sheet")}</button>
          {onChecklist && (     /* phones: the header's Checklist button is hidden, so it is here too */
            <button role="menuitem" onClick={run(onChecklist)}><Icon name="checks" />
              Checklist{checklistCount ? ` (${checklistCount.met}/${checklistCount.applicable} met)` : ""}</button>
          )}
          {conv && <>
            <button role="menuitem" onClick={run(onRename)}><Icon name="edit" />{tr("Rename")}</button>
            <button role="menuitem" onClick={run(() => onPin(!conv.pinned))}><Icon name="pin" />{conv.pinned ? "Unpin" : "Pin"}</button>
            <button role="menuitem" onClick={run(() => onArchive(true))}><Icon name="archive" />{tr("Archive")}</button>
            {confirm
              ? <button role="menuitem" className="danger-text" onClick={run(onDelete)}><Icon name="trash" />{tr("Confirm delete")}</button>
              : <button role="menuitem" className="danger-text" onClick={() => setConfirm(true)}><Icon name="trash" />{tr("Delete")}</button>}
          </>}
        </div>
      )}
    </div>
  );
}

/** The loan case the chat is on ("Case 1 of 2 · LAP · Self-employed · Pune"): what follow-ups are answered for.
 *  Subject only; the customer's figures stay on the server. */
const CASE_CHIP_KEY = "um.caseChipHidden";               // per viewer: the chip folded to its tag, to read answers
const readHidden = () => { try { return localStorage.getItem(CASE_CHIP_KEY) === "1"; } catch { return false; } };

function LoanCaseChip({ lc, onCopy }) {
  const [hidden, setHidden] = useState(readHidden);
  const toggle = () => setHidden((h) => {
    try { localStorage.setItem(CASE_CHIP_KEY, h ? "0" : "1"); } catch { /* private window: just this view */ }
    return !h;
  });
  const items = lc.items?.length ? lc.items.map((i) => i.value).join(" · ") : "Details not given yet";
  const updated = lc.updated?.length ? `Updated: ${lc.updated.join(", ")}` : "";
  const name = lc.total > 1 ? `Case ${lc.ordinal} of ${lc.total}` : "Active case";
  const tag = (
    <button type="button" className="loan-case-tag" onClick={toggle} aria-expanded={!hidden}
            title={hidden ? tr("Show the case details") : tr("Hide the case details")}>
      {lc.paused ? `${name} paused` : name}
      <Icon name="chevron" size={13} className={`loan-case-chev${hidden ? "" : " open"}`} />
    </button>
  );
  if (hidden) return <div className="loan-case is-hidden">{tag}</div>;
  return (
    <div className={`loan-case${lc.paused ? " is-paused" : ""}`} role="status" aria-live="polite"
         title={lc.paused ? "General questions now. Mention the customer or give a detail to continue this case."
                          : "Follow-up questions are answered for this case. Name another customer to switch."}>
      {tag}
      <span className="loan-case-items">{items}</span>
      {lc.paused ? <span className="loan-case-note">{tr("General questions")}</span>
                 : updated && <span className="loan-case-note">{updated}</span>}
      {onCopy && !lc.paused && (
        <button type="button" className="loan-case-copy" onClick={onCopy}
                title={tr("Put this case's details into the case sheet (answers already there are kept)")}>
          Copy to case sheet
        </button>
      )}
    </div>
  );
}

export default function ChatView({ c, conv, title, health, isAdmin, isCustomer, sidebarOpen, onOpenSidebar, onNewChat,
                                   onRename, onPin, onArchive, onDelete, usage, onViewUsage, onAskSupport,
                                   onVoiceHistory, can = () => true }) {
  // can(feature): what this account may use (/api/auth/me "features"; app/core/permissions.py)
  const [sheetOpen, setSheetOpen] = useState(false);
  const [formOpen, setFormOpen] = useState(false);      // "Fill the form" (QUESTION_TEMPLATES=on)
  const [panel, setPanel] = useState("sheet");          // the side panel's tab: "sheet" or "checklist"
  const [clCounts, setClCounts] = useState(null);       // the top lender's checklist counts, for the header button
  const checklistOn = !!health?.checklist && can("checklist");
  const [mode, setMode] = useState(c.defaultMode);
  const [renaming, setRenaming] = useState(false);
  const [draftTitle, setDraftTitle] = useState("");
  const [atBottom, setAtBottom] = useState(true);
  const stick = useRef(true);
  const scroller = useRef(null);
  const { data, view, busy } = c;
  const messages = data.messages;
  const questions = useMemo(() => new Map(messages.filter((m) => m.role === "user").map((m) => [m.id, m.text])), [messages]);
  const empty = messages.length === 0 && c.status === "ready";

  useEffect(() => {                            // below 1280px the sheet is an overlay: close it when shrinking
    const mq = window.matchMedia("(min-width: 1280px)");
    const onChange = (e) => { if (!e.matches) setSheetOpen(false); };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  useEffect(() => { setRenaming(false); setClCounts(null); }, [c.key]);
  const openChecklist = useCallback(() => { setPanel("checklist"); setSheetOpen(true); }, []);
  // a loan case typed in the chat (the context chip), checked on the server when the sheet has no loan type
  const typedCase = !data.case?.loan_type && c.id && data.loanCase?.id && !data.loanCase.paused ? data.loanCase : null;
  const hasLoanType = !!data.case?.loan_type || !!typedCase;

  // Auto-scroll: follow new content while the reader is at the bottom; stop when they scroll up.
  const onScroll = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM;
    stick.current = near;
    setAtBottom(near);
  }, []);
  const toBottom = useCallback((smooth) => {
    const el = scroller.current;
    if (!el) return;
    stick.current = true;
    setAtBottom(true);
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }, []);
  const last = messages.at(-1);
  useLayoutEffect(() => { stick.current = true; toBottom(false); }, [c.key, toBottom]);
  useLayoutEffect(() => { if (last?.role === "user") toBottom(false); }, [messages.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const sig = `${messages.length}:${last?.text?.length || 0}:${last?.stages?.length || 0}:${last?.sources ? 1 : 0}:${busy}:${c.steps.length}`;
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [sig]);

  let lastQ = -1, lastResult = -1;
  messages.forEach((m, i) => { if (m.kind === "question") lastQ = i; if (m.kind === "result") lastResult = i; });
  const answering = !busy && view.question && (lastResult < lastQ || mode === "answer");
  const activeQ = answering && lastQ > lastResult && messages[lastQ].key === view.question.key ? lastQ : -1;
  const repeatQ = answering && activeQ === -1 && c.status === "ready" && mode === "answer";
  const answeredCount = view.summary.filter((s) => !s.skipped).length;
  const [prefill, setPrefill] = useState(null);
  useEffect(() => {                                  // a question handed over from Tools (placed in the box, not sent)
    const text = takeAsk();
    if (text) setPrefill({ text, n: Date.now() });
  }, [c.key]);
  const send = c.send;
  const suggest = useCallback((a, mode) => (a.send ? send(a.text, mode || "kb") : setPrefill({ text: a.text, n: Date.now() })),
    [send]);
  const supportLinks = useSupportLinks({ conversation_id: c.id || "" });     // "Sent to support" under responses
  // Questions that can be edited: typed, with only chat after them (app/services/question_edit.py checks this too).
  const editableIds = useMemo(() => {
    const ids = new Set();
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      const m = messages[i];
      const typed = m.role === "user" && (m.mode === "ask" || m.mode === "kb");
      if (typed) ids.add(m.id);
      else if (m.kind !== "answer" && m.kind !== "error") break;
    }
    return ids;
  }, [messages]);
  const actions = useMemo(() => ({ retry: c.retry, retryOnPlan: c.retryOnPlan, resume: c.resume, regenerate: c.regenerate,
                                    rate: c.rate, explain: c.explain, moreBankers: c.moreBankers, suggest,
                                    editQuestion: c.id ? c.editQuestion : null,
                                    askSupport: c.id ? onAskSupport : null,
                                    downloadPdf: c.id ? c.downloadPdf : null,
                                    openChecklist: checklistOn ? openChecklist : null,
                                    openTypedChecklist: checklistOn && typedCase ? openChecklist : null }),
    [c.retry, c.retryOnPlan, c.resume, c.regenerate, c.rate, c.explain, c.moreBankers, c.downloadPdf, suggest, c.id, onAskSupport,
     checklistOn, openChecklist, !!typedCase]); // eslint-disable-line react-hooks/exhaustive-deps

  const voice = useVoice({ convKey: c.key, langKey: c.key, messages, busy: !!busy, send: c.send, stop: c.stop, choose: c.choose,
                           confirmAnswer: c.confirm, find: c.find, canFind: c.canFind, question: view.question,
                           loanType: data.case?.loan_type, mode, modes: VOICE_MODES, onHistory: onVoiceHistory });
  const composer = c.status === "ready" && (
    <>
      <VoiceBar key={c.key} voice={voice} title={title} history={conv?.voice} />
      <Composer convKey={c.key} modes={c.modes} defaultMode={c.defaultMode} question={view.question}
                busy={!!busy && !c.streaming} streaming={c.streaming} onSend={c.send} onStop={c.stop} onMode={setMode}
                placeholder={empty ? "Ask anything" : undefined} prefill={prefill}
                mic={<MicButton voice={voice} disabled={!!busy} />} />
    </>
  );

  function startRename() { setDraftTitle(title); setRenaming(true); }
  async function saveRename(e) {
    e?.preventDefault();
    const t = draftTitle.trim();
    setRenaming(false);
    if (t && t !== title) await onRename(t).catch(() => {});
  }

  return (
    <div className={`chat-main${empty ? " is-empty" : ""}${sheetOpen ? " sheet-open" : ""}${sheetOpen && checklistOn && panel === "checklist" ? " wide-panel" : ""}`}>
      <header className="topbar">
        {!sidebarOpen && (
          <button className="icon-btn" aria-label={tr("Open sidebar")} onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>
        )}
        {renaming ? (
          <form className="title-edit" onSubmit={saveRename}>
            <label htmlFor="title-input" className="sr-only">{tr("Chat name")}</label>
            <input id="title-input" autoFocus maxLength={120} value={draftTitle} onChange={(e) => setDraftTitle(e.target.value)}
                   onBlur={saveRename} onKeyDown={(e) => { if (e.key === "Escape") setRenaming(false); }} />
          </form>
        ) : <h1 className="top-title" title={title}>{conv?.pinned && <Icon name="pin" size={14} className="pin-mark" />}{title}</h1>}
        <span className={`status-dot ${health.ok === true ? "ok" : health.ok === false ? "bad" : ""}`} title={health.text}
              role="status" aria-label={health.text} />
        {answeredCount > 0 && (
          <button className={`btn btn-ghost btn-sm sheet-toggle${sheetOpen && panel === "sheet" ? " on" : ""}`}
                  aria-expanded={sheetOpen && panel === "sheet"}
                  onClick={() => { setPanel("sheet"); setSheetOpen((o) => !(o && panel === "sheet")); }}>
            <Icon name="sheet" size={16} /><span>{tr("Case sheet")}</span><span className="count">{answeredCount}</span>
          </button>
        )}
        {checklistOn && hasLoanType && (
          <button className={`btn btn-ghost btn-sm sheet-toggle${sheetOpen && panel === "checklist" ? " on" : ""}`}
                  aria-expanded={sheetOpen && panel === "checklist"}
                  onClick={() => { setPanel("checklist"); setSheetOpen((o) => !(o && panel === "checklist")); }}>
            <Icon name="checks" size={16} /><span>{tr("Checklist")}</span>
            {clCounts && <span className="count">{clCounts.met}/{clCounts.applicable}</span>}
          </button>
        )}
        <button className="icon-btn" aria-label={tr("New chat")} title={tr("New chat")} onClick={onNewChat}><Icon name="compose" size={20} /></button>
        <TopMenu conv={conv} onRename={startRename} onPin={onPin} onArchive={onArchive} onDelete={onDelete}
                 onSheet={() => { setPanel("sheet"); setSheetOpen(true); }}
                 onChecklist={checklistOn && hasLoanType ? openChecklist : null} checklistCount={clCounts} />
      </header>

      <div className="thread-scroll" ref={scroller} onScroll={onScroll}>
        {c.status === "loading" && <div className="thread"><Thinking label="Loading chat" /></div>}
        {(c.status === "missing" || c.status === "error") && (
          <div className="thread"><p className="msg-error center">{c.status === "missing" ? "This chat was not found. It may have been deleted." : c.error}</p></div>
        )}
        {empty && (
          <div className="hero">
            <span className="logo xl" aria-hidden="true"></span>
            <h2>{tr("How can I help you?")}</h2>
            <UsageWarning usage={usage} onView={onViewUsage} />
            <div className="hero-composer">{composer}</div>
            {checklistOn && view.question?.options && (
              <div className="suggestions">
                <button className="suggestion" disabled={!!busy}
                        onClick={() => { openChecklist(); document.querySelector(".case-start .chip")?.focus(); }}>
                  <b>{tr("Loan checklist")}</b><span>{tr("Check a case against the 21 lender checkpoints. Pick the loan type below to start.")}</span>
                </button>
              </div>
            )}
            {view.question?.options && (
              <div className="case-start">
                <p>{tr("Or match lenders for a case. Pick the loan type:")}</p>
                <div className="chips center" role="group" aria-label={view.question.text}>
                  {view.question.options.map((o) => (
                    <button key={o} className="chip" disabled={!!busy} onClick={() => c.choose(o)}>{o}</button>
                  ))}
                </div>
              </div>
            )}
            {c.error && <p className="msg-error">{c.error}</p>}
          </div>
        )}
        {!empty && c.status === "ready" && (
          <div className="thread">
            {messages.map((m, i) => (
              <Message key={m.id} m={m} c={c} active={i === activeQ} last={i === messages.length - 1}
                       onSuggest={(s) => c.send(s, "ask")} isAdmin={isAdmin} actions={actions}
                       loanQuestion={isCustomer && m.kind === "answer" ? questions.get(m.replyTo) ?? "" : null}
                       supportLink={supportLinks[m.id]} editable={editableIds.has(m.id)} hasLater={i + 2 < messages.length} />
            ))}
            {repeatQ && (
              <Message m={{ id: "open-q", role: "assistant", kind: "question", text: view.question.text, detail: view.question.detail }} c={c} active
                       last={false} onSuggest={() => {}} isAdmin={isAdmin} actions={actions} />
            )}
            {busy === "recommend" && <Thinking label="Checking lender policies" steps={c.steps} />}
            {(busy === "describe" || busy === "answer") && <Thinking label={busy === "describe" ? "Reading the description" : "Thinking"} />}
          </div>
        )}
      </div>

      {!empty && (
        <div className="composer-wrap">
          {!atBottom && (
            <button className="jump" aria-label={tr("Scroll to the latest message")} onClick={() => toBottom(true)}>
              <Icon name="arrowDown" size={18} />
            </button>
          )}
          {c.canFind && !busy && c.status === "ready" && (
            <div className="ready-bar">
              <span>{c.hasResult ? "The case changed since the last search." : view.message}</span>
              <button className="btn btn-primary btn-sm" onClick={c.find}>{tr("Find suitable banks")}</button>
            </div>
          )}
          {c.formOn && can("templates_form") && !busy && c.status === "ready" && (
            <div className="form-bar">
              <button className="btn btn-ghost btn-sm" onClick={() => setFormOpen(true)}>
                <Icon name="sheet" size={15} /><span>{data.filled?.length ? tr("Review the details in the form") : tr("Fill the form")}</span>
              </button>
              <span className="small muted">{tr("All the questions at once; or keep answering here, or describe the case.")}</span>
            </div>
          )}
          <UsageWarning usage={usage} onView={onViewUsage} />
          {data.loanCase && c.status === "ready" &&
            <LoanCaseChip lc={data.loanCase} onCopy={!busy && c.id ? c.copyCaseToSheet : null} />}
          {composer}
          <p className="fineprint">{tr("AI answers can be wrong. Lender matches are indicative, not a sanction.")}</p>
        </div>
      )}

      {formOpen && (
        <CaseForm key={c.key} caseData={data.case} highlight={data.filled || []}
                  onSaved={(r, saved) => c.applyForm(r, saved)} onClose={() => setFormOpen(false)} />
      )}
      {sheetOpen && (
        <>
          <div className="scrim sheet-scrim" onClick={() => setSheetOpen(false)} />
          {checklistOn && panel === "checklist" ? (
            <ChecklistPanel key={c.key} caseData={data.case} loanCase={typedCase} conversationId={c.id} chatKey={c.id || c.key} disabled={!!busy} onCounts={setClCounts}
                            tabs={<PanelTabs tab={panel} onTab={setPanel} />}
                            onAsk={(text) => { setPrefill({ text, n: Date.now() }); if (window.innerWidth < 1280) setSheetOpen(false); }}
                            onClose={() => setSheetOpen(false)} />
          ) : (
            <CaseSheet items={view.summary} answered={view.answered} total={view.total} check={view.check} disabled={!!busy}
                       tabs={checklistOn && hasLoanType ? <PanelTabs tab={panel} onTab={setPanel} /> : null}
                       onChange={(k) => { c.change(k); if (window.innerWidth < 1280) setSheetOpen(false); }}
                       onClose={() => setSheetOpen(false)} />
          )}
        </>
      )}
    </div>
  );
}
