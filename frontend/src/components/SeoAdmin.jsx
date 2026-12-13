import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import FormattedTextEditor from "./FormattedTextEditor.jsx";
import "./seoAdmin.css";

// Admin > SEO (SEO_ADMIN_PROMPT.md stage 1): the public Marketplace pages' search text. An admin edits a page's
// title, description, H1, FAQs, search visibility and preview image as a draft, then publishes it: the server applies
// it to the next page view, no rebuild. Empty fields keep the page's own text from the code.

const EMPTY = { title: "", description: "", h1: "", faq: [], faq_mode: "append", noindex: false, og_image: "", blocks: {}, texts: {} };
const CHANGE_NAMES = { blocks: "sections", texts: "intro", og_image: "preview image", faq: "FAQs", h1: "H1", noindex: "hidden from search" };

function SectionEditor({ section, value, onDone, onCancel }) {
  const [title, setTitle] = useState(value?.title ?? section.title);
  const [text, setText] = useState(value?.text ?? section.text);
  const [error, setError] = useState("");
  const preview = useCallback((body) => api.adminSeoPreview(title, body), [title]);
  return (
    <div className="seo-section-editor">
      <label>Section heading<input maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <FormattedTextEditor text={text} onChange={setText} preview={preview} onError={setError} label="Section text" />
      <div className="row-gap">
        <button type="button" className="btn btn-primary btn-sm" disabled={!!error || !title.trim()} onClick={() => onDone({ title, text })}>Keep in the draft</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}
const STATUS = { default: "Page's own text", draft: "Draft", published: "Published", "published + draft": "Published + draft" };
const when = (ts) => (ts ? new Date(ts).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");

function Counter({ value, fallback, range }) {
  const length = (value || fallback || "").length;
  const ok = length >= range[0] && length <= range[1];
  return <span className={`seo-count ${ok ? "ok" : "warn"}`}>{length} / {range[0]}–{range[1]}{value ? "" : " (page's own)"}</span>;
}

function GooglePreview({ title, description, path }) {
  return (
    <div className="seo-google" aria-label="How a search result may look">
      <span className="seo-google-url">9paisa.com{path === "/" ? "" : ` › ${path.replace(/^\//, "").split("/").join(" › ")}`}</span>
      <span className="seo-google-title">{title.length > 60 ? `${title.slice(0, 59)}…` : title}</span>
      <span className="seo-google-desc">{description.length > 160 ? `${description.slice(0, 159)}…` : description}</span>
    </div>
  );
}

function Editor({ path, limits, onChanged, onClose }) {
  const [d, setD] = useState(null);
  const [f, setF] = useState(EMPTY);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [openSection, setOpenSection] = useState(null);

  const take = useCallback((detail) => {
    setD(detail);
    const source = detail.draft ?? detail.published ?? {};
    setF({ ...EMPTY, ...source, blocks: Object.fromEntries(Object.entries(source.blocks ?? {}).map(([k, b]) => [k, { title: b.title, text: b.text }])),
      texts: source.texts ?? {} });
    setOpenSection(null);
  }, []);
  useEffect(() => { api.adminSeoPage(path).then(take).catch((e) => setMsg(e.message)); }, [path, take]);

  async function run(fn, done) {
    setBusy(true); setMsg("");
    try { take(await fn()); onChanged(); if (done) setMsg(done); }
    catch (e) { setMsg(e.message); }
    finally { setBusy(false); }
  }
  if (!d) return <section className="panel"><p className="muted">{msg || "Loading…"}</p></section>;

  const page = d.page;
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const setFaq = (i, j, value) => setF((x) => ({ ...x, faq: x.faq.map((row, k) => (k === i ? (j ? [row[0], value] : [value, row[1]]) : row)) }));
  const title = f.title.trim() || page.title;
  const description = f.description.trim() || page.description;
  const save = () => run(() => api.adminSeoSaveDraft({ path, ...f, faq: f.faq.filter(([q, a]) => q.trim() || a.trim()) }), "Draft saved. Publish it to make it live.");
  const setBlock = (name, value) => setF((x) => {
    const blocks = { ...x.blocks };
    if (value) blocks[name] = value; else delete blocks[name];
    return { ...x, blocks };
  });

  return (
    <section className="panel seo-editor">
      <div className="panel-head">
        <h2>{page.path}</h2>
        <div className="row-gap">
          <a className="btn btn-ghost btn-sm" href={page.path} target="_blank" rel="noreferrer">Open page</a>
          <button className="btn btn-ghost btn-sm" onClick={onClose}>Back to the list</button>
        </div>
      </div>
      <p className="hint">Empty fields keep the page's own text (shown greyed). A draft changes nothing until you publish it;
        published edits show on the next page view. {d.published_at && `Last published ${when(d.published_at)}.`}
        {d.draft && ` Draft saved ${when(d.draft_updated)}.`}</p>

      <GooglePreview title={title} description={description} path={page.path} />
      {d.warnings.length > 0 && (
        <ul className="seo-warnings">{d.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
      )}

      <div className="form-grid seo-form">
        <label className="span-2">Title <Counter value={f.title.trim()} fallback={page.title} range={limits.title} />
          <input maxLength={120} value={f.title} onChange={set("title")} placeholder={page.title} /></label>
        <label className="span-2">Meta description <Counter value={f.description.trim()} fallback={page.description} range={limits.description} />
          <textarea rows={3} maxLength={320} value={f.description} onChange={set("description")} placeholder={page.description} /></label>
        <label className="span-2">H1 heading (the page's main heading)
          <input maxLength={150} value={f.h1} onChange={set("h1")} placeholder={page.h1} /></label>
        <label className="span-2">Social preview image (https:// link or a path on this site, 1200 × 630)
          <input maxLength={500} value={f.og_image} onChange={set("og_image")} placeholder="https://9paisa.com/icons/…" /></label>
      </div>

      {d.intro != null && <>
        <h3 className="sub-h">Intro paragraph</h3>
        <label className="seo-intro">The paragraph under the heading (plain text)
          <textarea rows={3} maxLength={600} value={f.texts.intro ?? ""} placeholder={d.intro}
                    onChange={(e) => setF((x) => ({ ...x, texts: e.target.value ? { intro: e.target.value } : {} }))} /></label>
      </>}

      {d.sections.length > 0 && <>
        <h3 className="sub-h">Page sections</h3>
        <p className="hint">Rewrite a section's words. Sections with cards, calculators or computed tables stay as the code has them.
          A rewritten section keeps the page's design.</p>
        <ul className="seo-sections">
          {d.sections.map((section) => <li key={section.name}>
            <div className="seo-section-row">
              <span><b>{f.blocks[section.name]?.title ?? section.label}</b>
                {f.blocks[section.name] ? <span className="tag on">Rewritten</span> : <span className="tag">Page's own</span>}</span>
              <span className="row-gap">
                <button type="button" className="link small" onClick={() => setOpenSection(openSection === section.name ? null : section.name)}>
                  {openSection === section.name ? "Close" : "Edit"}</button>
                {f.blocks[section.name] && <button type="button" className="link small danger-text" onClick={() => setBlock(section.name, null)}>Use the page's own</button>}
              </span>
            </div>
            {openSection === section.name && <SectionEditor section={section} value={f.blocks[section.name]}
              onDone={(value) => { setBlock(section.name, value); setOpenSection(null); setMsg("Section kept in the form. Save the draft to keep it."); }}
              onCancel={() => setOpenSection(null)} />}
          </li>)}
        </ul>
      </>}

      <h3 className="sub-h">FAQs</h3>
      <p className="hint">The page has {page.faq.length} FAQ{page.faq.length === 1 ? "" : "s"} of its own. Search engines read
        them from the page and its FAQ data; keep answers short, exact and true for every lender.</p>
      <div className="row-gap seo-mode">
        <label className="check"><input type="radio" name="faq_mode" value="append" checked={f.faq_mode !== "replace"} onChange={set("faq_mode")} /> Add after the page's own</label>
        <label className="check"><input type="radio" name="faq_mode" value="replace" checked={f.faq_mode === "replace"} onChange={set("faq_mode")} /> Show only these</label>
      </div>
      {f.faq_mode !== "replace" && page.faq.length > 0 && (
        <details className="seo-own-faq"><summary>The page's own FAQs</summary>
          <ol>{page.faq.map(([q]) => <li key={q}>{q}</li>)}</ol></details>
      )}
      {f.faq.map(([q, a], i) => (
        <div className="seo-faq-row" key={i}>
          <input maxLength={200} value={q} onChange={(e) => setFaq(i, 0, e.target.value)} placeholder="Question" aria-label={`Question ${i + 1}`} />
          <textarea rows={2} maxLength={1500} value={a} onChange={(e) => setFaq(i, 1, e.target.value)} placeholder="Answer" aria-label={`Answer ${i + 1}`} />
          <button type="button" className="link small danger-text" onClick={() => setF((x) => ({ ...x, faq: x.faq.filter((_, k) => k !== i) }))}>Remove</button>
        </div>
      ))}
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setF((x) => ({ ...x, faq: [...x.faq, ["", ""]] }))}>Add an FAQ</button>

      <label className="check seo-noindex"><input type="checkbox" checked={!!f.noindex} onChange={set("noindex")} /> Hide this page
        from search results (noindex, and left out of the sitemap)</label>

      <div className="row-gap seo-actions">
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={save}>Save draft</button>
        <button className="btn btn-primary btn-sm" disabled={busy || d.draft == null}
                onClick={() => run(() => api.adminSeoPublish(path), "Published. It shows on the next page view.")}>Publish draft</button>
        <button className="btn btn-ghost btn-sm" disabled={busy || d.draft == null}
                onClick={() => run(() => api.adminSeoDiscard(path), "Draft discarded.")}>Discard draft</button>
        <button className="btn btn-ghost btn-sm danger-text" disabled={busy || (d.draft == null && d.published == null)}
                onClick={() => window.confirm("Remove this page's edits and show its own text again?") && run(() => api.adminSeoReset(path), "Back to the page's own text.")}>Reset to the page's own text</button>
      </div>
      {msg && <p className="hint" role="status">{msg}</p>}

      <h3 className="sub-h">Version history</h3>
      {d.versions.length === 0 ? <p className="muted small">Nothing published yet.</p> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>When</th><th>By</th><th>What</th><th>Changes</th><th /></tr></thead>
          <tbody>{d.versions.map((v) => (
            <tr key={v.id}>
              <td className="small nowrap">{when(v.ts)}</td>
              <td className="small">{v.by}</td>
              <td className="small">{v.note}</td>
              <td className="small">{Object.keys(v.data).filter((k) => k !== "faq_mode").map((k) => CHANGE_NAMES[k] ?? k).join(", ") || <span className="muted">page's own text</span>}</td>
              <td className="actions"><button className="link small" disabled={busy}
                onClick={() => run(() => api.adminSeoRestore(path, v.id), "Version put into the draft. Publish it to make it live.")}>Restore as draft</button></td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </section>
  );
}

const SEVERITY = { error: "Fix now", warning: "Should fix", info: "To know" };

/** Stage 5: what to fix, read from the pages as search engines get them. */
function HealthView({ onEdit }) {
  const [r, setR] = useState(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const run = useCallback(() => {
    setBusy(true); setMsg("");
    api.adminSeoHealth().then(setR).catch((e) => setMsg(e.message)).finally(() => setBusy(false));
  }, []);
  useEffect(() => { run(); }, [run]);
  if (!r) return <section className="panel"><p className={msg ? "err" : "muted"}>{msg || "Checking every page…"}</p></section>;
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>SEO health <span className="count">{r.pages} pages</span></h2>
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={run}>{busy ? "Checking…" : "Check again"}</button>
      </div>
      <p className="hint">Read from each page as search engines get it, with published edits and articles. Checked {when(r.generated)};
        build of {when(r.build)}.</p>
      <div className="seo-health-counts">
        {["error", "warning", "info"].map((sev) => <span key={sev} className={`seo-health-count ${sev}`}><b>{r.counts[sev]}</b> {SEVERITY[sev]}</span>)}
      </div>
      {msg && <p className="err" role="alert">{msg}</p>}
      {r.checks.map((check) => (
        <details key={check.id} className={`seo-health-check ${check.severity}`} open={check.severity === "error" && check.items.length > 0}>
          <summary><span className={`seo-dot ${check.items.length ? check.severity : "ok"}`} aria-hidden="true" />
            {check.label} <span className="count">{check.items.length}</span></summary>
          {check.items.length === 0 ? <p className="muted small">None.</p> : (
            <div className="table-wrap"><table className="table">
              <tbody>{check.items.map((item) => <tr key={item.path + item.detail}>
                <td className="small"><code>{item.path}</code></td>
                <td className="small">{item.detail}</td>
                <td className="actions">
                  <a className="link small" href={item.path} target="_blank" rel="noreferrer">Open</a>
                  {item.editable ? <button className="link small" onClick={() => onEdit(item.path)}>Edit</button>
                    : <span className="muted small">Learn articles tab</span>}
                </td>
              </tr>)}</tbody>
            </table></div>
          )}
        </details>
      ))}
    </section>
  );
}

/** Stage 5: verification codes, the default preview image and X cards. */
function SettingsView() {
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.adminSeoSettings().then(setF).catch((e) => setMsg(e.message)); }, []);
  if (!f) return <section className="panel"><p className={msg ? "err" : "muted"}>{msg || "Loading…"}</p></section>;
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  async function save(e) {
    e.preventDefault();
    setBusy(true); setMsg("");
    try { setF(await api.adminSeoSaveSettings(f)); setMsg("Saved. Pages show it within a few seconds."); }
    catch (x) { setMsg(x.message); }
    finally { setBusy(false); }
  }
  return (
    <form className="panel" onSubmit={save}>
      <div className="panel-head"><h2>Search and sharing settings</h2></div>
      <h3 className="sub-h">Site ownership</h3>
      <p className="hint">In Google Search Console or Bing Webmaster Tools, add the site, choose the <b>HTML tag</b> method and paste the
        tag (or only its content="…" code) here, save, then press Verify there. Then submit the sitemap: <code>/sitemap.xml</code>.</p>
      <div className="form-grid seo-form">
        <label className="span-2">Google Search Console code
          <input value={f.google_verification} onChange={set("google_verification")} placeholder='<meta name="google-site-verification" content="…">' /></label>
        <label className="span-2">Bing Webmaster Tools code
          <input value={f.bing_verification} onChange={set("bing_verification")} placeholder='<meta name="msvalidate.01" content="…">' /></label>
      </div>
      <h3 className="sub-h">Link previews</h3>
      <div className="form-grid seo-form">
        <label className="span-2">Default preview image (pages without their own; https:// or a path on this site, 1200 × 630)
          <input value={f.default_og_image} onChange={set("default_og_image")} placeholder="https://9paisa.com/icons/…" /></label>
        <label>X (Twitter) card
          <select value={f.twitter_card} onChange={set("twitter_card")}>
            <option value="summary_large_image">Large picture</option><option value="summary">Small picture</option>
          </select></label>
        <label>The site's X handle (only if it has one)
          <input value={f.twitter_site} onChange={set("twitter_site")} placeholder="@handle" maxLength={16} /></label>
      </div>
      <div className="row-gap seo-actions"><button className="btn btn-primary btn-sm" disabled={busy}>{busy ? "Saving…" : "Save"}</button></div>
      {msg && <p className="hint" role="status">{msg}</p>}
    </form>
  );
}

export default function SeoAdmin() {
  const [view, setView] = useState("pages");
  const [openPath, setOpenPath] = useState(null);
  return (
    <div className="admin-section">
      <div className="seo-views" role="tablist" aria-label="SEO">
        {[["pages", "Pages"], ["health", "Health"], ["settings", "Settings"]].map(([id, label]) =>
          <button key={id} type="button" role="tab" aria-selected={view === id} className={view === id ? "on" : ""}
                  onClick={() => { setView(id); setOpenPath(null); }}>{label}</button>)}
      </div>
      {view === "pages" && <PagesView key={openPath ?? "list"} initialOpen={openPath} />}
      {view === "health" && <HealthView onEdit={(path) => { setOpenPath(path); setView("pages"); }} />}
      {view === "settings" && <SettingsView />}
    </div>
  );
}

function PagesView({ initialOpen }) {
  const [data, setData] = useState(null);
  const [msg, setMsg] = useState("");
  const [q, setQ] = useState("");
  const [only, setOnly] = useState("");
  const [open, setOpen] = useState(initialOpen ?? null);
  const load = useCallback(() => api.adminSeoPages().then(setData).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => {
    if (!data) return [];
    const term = q.trim().toLowerCase();
    return data.pages.filter((p) => (!term || `${p.path} ${p.title}`.toLowerCase().includes(term))
      && (!only || (only === "edited" ? p.status !== "default" : only === "warnings" ? p.warnings.length > 0 : p.noindex)));
  }, [data, q, only]);

  if (!data) return msg ? <p className="err">{msg}</p> : <p className="muted">Loading…</p>;
  if (open) return <div className="admin-section"><Editor path={open} limits={data.limits} onChanged={load} onClose={() => setOpen(null)} /></div>;
  const edited = data.pages.filter((p) => p.status !== "default").length;
  const warned = data.pages.filter((p) => p.warnings.length).length;
  return (
    <div className="admin-section">
      <section className="panel">
        <div className="panel-head">
          <h2>Marketplace pages <span className="count">{data.pages.length}</span></h2>
        </div>
        <p className="hint">The public pages search engines see. Edit a page's title, description, heading and FAQs; publish to
          apply at once. {edited} edited · {warned} with warnings.</p>
        <div className="row-gap seo-filters">
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search path or title" aria-label="Search pages" />
          <select value={only} onChange={(e) => setOnly(e.target.value)} aria-label="Show">
            <option value="">All pages</option><option value="edited">Edited</option>
            <option value="warnings">With warnings</option><option value="noindex">Hidden from search</option>
          </select>
        </div>
        {msg && <p className="err" role="alert">{msg}</p>}
        <div className="table-wrap">
          <table className="table seo-table">
            <thead><tr><th>Page</th><th>Title and description</th><th>Status</th><th className="num">Words</th><th>Warnings</th><th /></tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.path}>
                <td className="small"><code>{p.path}</code></td>
                <td><b className="block">{p.title}</b><small className="muted">{p.description}</small></td>
                <td className="small nowrap"><span className={`tag ${p.status === "default" ? "" : "on"}`}>{STATUS[p.status]}</span>
                  {p.noindex && <span className="tag off">noindex</span>}</td>
                <td className="num">{p.words ?? "–"}</td>
                <td className="small">{p.warnings.length ? <span title={p.warnings.join("\n")}>{p.warnings.length}: {p.warnings[0]}</span> : <span className="muted">None</span>}</td>
                <td className="actions"><button className="link small" onClick={() => setOpen(p.path)}>Edit</button></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        {rows.length === 0 && <p className="empty">No pages match.</p>}
      </section>
    </div>
  );
}
