import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import FormattedTextEditor from "./FormattedTextEditor.jsx";
import "./seoAdmin.css";

// Admin > Learn articles (SEO_ADMIN_PROMPT.md stage 3): guides at /marketplace/learn/<address>. Write a new one, or
// edit an article from the code (yours replaces it while published). Draft, publish, unpublish, versions. Published
// articles appear in Learn, the sitemap and search data at once; the server writes their page from the text.

const EMPTY = { title: "", summary: "", category: "", body: "", faq: [], related: [], author: "", reviewer: "", named_ok: false };
const STATUS = { code: "In code", draft: "Draft", published: "Published", "published + draft": "Published + draft" };
const when = (ts) => (ts ? new Date(ts).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const slugify = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80);

function Count({ value, range }) {
  const ok = value.length >= range[0] && value.length <= range[1];
  return <span className={`seo-count ${ok ? "ok" : "warn"}`}>{value.length} / {range[0]}–{range[1]}</span>;
}

/** Rows of two text fields (FAQs, related links). */
function Pairs({ rows, onChange, labels, limits, multiline }) {
  const set = (i, j, value) => onChange(rows.map((row, k) => (k === i ? (j ? [row[0], value] : [value, row[1]]) : row)));
  return <>
    {rows.map(([a, b], i) => <div className="seo-faq-row" key={i}>
      <input maxLength={limits[0]} value={a} onChange={(e) => set(i, 0, e.target.value)} placeholder={labels[0]} aria-label={`${labels[0]} ${i + 1}`} />
      {multiline ? <textarea rows={2} maxLength={limits[1]} value={b} onChange={(e) => set(i, 1, e.target.value)} placeholder={labels[1]} aria-label={`${labels[1]} ${i + 1}`} />
        : <input maxLength={limits[1]} value={b} onChange={(e) => set(i, 1, e.target.value)} placeholder={labels[1]} aria-label={`${labels[1]} ${i + 1}`} />}
      <button type="button" className="link small danger-text" onClick={() => onChange(rows.filter((_, k) => k !== i))}>Remove</button>
    </div>)}
    <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange([...rows, ["", ""]])}>Add</button>
  </>;
}

function Editor({ slug: initialSlug, categories, onChanged, onClose }) {
  const isNew = !initialSlug;
  const [slug, setSlug] = useState(initialSlug || "");
  const [d, setD] = useState(null);
  const [f, setF] = useState(EMPTY);
  const [msg, setMsg] = useState("");
  const [bodyError, setBodyError] = useState("");
  const [busy, setBusy] = useState(false);
  const [slugTouched, setSlugTouched] = useState(false);

  const take = useCallback((detail) => {
    setD(detail);
    setF({ ...EMPTY, ...(detail.draft ?? detail.published ?? detail.code ?? {}) });
  }, []);
  useEffect(() => { if (!isNew) api.adminLearnArticle(initialSlug).then(take).catch((e) => setMsg(e.message)); }, [initialSlug, isNew, take]);

  const preview = useCallback((body) => api.adminLearnPreview(f.title || "Article", body), [f.title]);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  async function run(fn, done) {
    setBusy(true); setMsg("");
    try {
      const r = await fn();
      onChanged();
      if (r.deleted) { onClose(); return; }
      take(r);
      if (done) setMsg(done);
    } catch (e) { setMsg(e.message); }
    finally { setBusy(false); }
  }
  if (!isNew && !d) return <section className="panel"><p className="muted">{msg || "Loading…"}</p></section>;
  const limits = d?.limits ?? { title: [10, 110], summary: [50, 300] };
  const live = !!d?.published;
  const fixedSlug = !isNew || !!d;              // the address is fixed once the first draft is saved
  const save = () => run(() => api.adminLearnSaveDraft({ slug, ...f, faq: f.faq.filter(([q, a]) => q.trim() || a.trim()),
    related: f.related.filter(([n, h]) => n.trim() || h.trim()) }), "Draft saved. Publish it to put it on the site.");

  return (
    <section className="panel seo-editor">
      <div className="panel-head">
        <h2>{isNew ? "New article" : f.title || slug}</h2>
        <div className="row-gap">
          {(live || d?.code) && <a className="btn btn-ghost btn-sm" href={`/marketplace/learn/${slug}`} target="_blank" rel="noreferrer">Open page</a>}
          <button className="btn btn-ghost btn-sm" onClick={onClose}>Back to the list</button>
        </div>
      </div>
      <p className="hint">
        {d?.code && !live && "This article is in the code. Your edit replaces it on the site once you publish it; unpublish to bring the code's version back. "}
        {live && `Published ${when(d.published_at)}. `}{d?.draft && `Draft saved ${when(d.draft_updated)}. `}
        Write original, accurate guidance: no invented reviews, customer numbers or experts.
      </p>

      <div className="form-grid seo-form">
        <label className="span-2">Title <Count value={f.title} range={limits.title} />
          <input maxLength={110} value={f.title} onChange={(e) => { const title = e.target.value; setF((x) => ({ ...x, title }));
            if (isNew && !slugTouched) setSlug(slugify(title)); }} /></label>
        <label className="span-2">Address
          <span className="seo-slug">/marketplace/learn/<input value={slug} disabled={fixedSlug} maxLength={80} aria-label="Address"
            onChange={(e) => { setSlugTouched(true); setSlug(slugify(e.target.value)); }} /></span></label>
        <label>Category
          <input list="learn-categories" maxLength={30} value={f.category} onChange={set("category")} placeholder="e.g. Loans" />
          <datalist id="learn-categories">{categories.map((c) => <option key={c} value={c} />)}</datalist></label>
        <label className="span-2">Summary (also the description in search results) <Count value={f.summary} range={limits.summary} />
          <textarea rows={2} maxLength={300} value={f.summary} onChange={set("summary")} /></label>
      </div>

      <h3 className="sub-h">Article</h3>
      <div className="seo-section-editor">
        <FormattedTextEditor text={f.body} onChange={(body) => setF((x) => ({ ...x, body }))} preview={preview} onError={setBodyError}
          sections label="Article text" rows={22} />
      </div>

      <h3 className="sub-h">FAQs (optional)</h3>
      <Pairs rows={f.faq} onChange={(faq) => setF((x) => ({ ...x, faq }))} labels={["Question", "Answer"]} limits={[200, 1500]} multiline />

      <h3 className="sub-h">Related tools and pages (optional)</h3>
      <p className="hint">Paths on this site, e.g. /marketplace/emi-calculator.</p>
      <Pairs rows={f.related} onChange={(related) => setF((x) => ({ ...x, related }))} labels={["Name", "/marketplace/…"]} limits={[80, 200]} />

      <h3 className="sub-h">Author and reviewer (optional)</h3>
      <div className="form-grid seo-form">
        <label>Written by<input maxLength={80} value={f.author} onChange={set("author")} placeholder="Leave empty: “By 9paisa”" /></label>
        <label>Reviewed by<input maxLength={80} value={f.reviewer} onChange={set("reviewer")} /></label>
      </div>
      {(f.author.trim() || f.reviewer.trim()) && <label className="check"><input type="checkbox" checked={!!f.named_ok} onChange={set("named_ok")} /> These
        are real people who agreed to be named on this article</label>}

      <div className="row-gap seo-actions">
        <button className="btn btn-ghost btn-sm" disabled={busy || !slug || !!bodyError} onClick={save}>Save draft</button>
        <button className="btn btn-primary btn-sm" disabled={busy || !d?.draft}
                onClick={() => run(() => api.adminLearnPublish(slug), "Published. It is on the site now.")}>Publish draft</button>
        <button className="btn btn-ghost btn-sm" disabled={busy || !d?.draft}
                onClick={() => run(() => api.adminLearnDiscard(slug), "Draft discarded.")}>Discard draft</button>
        <button className="btn btn-ghost btn-sm danger-text" disabled={busy || !live}
                onClick={() => window.confirm(d?.code ? "Take your version off the site and show the code's article again?" : "Take this article off the site?")
                  && run(() => api.adminLearnUnpublish(slug), "Unpublished.")}>Unpublish</button>
      </div>
      {msg && <p className="hint" role="status">{msg}</p>}

      {d && <>
        <h3 className="sub-h">Version history</h3>
        {d.versions.length === 0 ? <p className="muted small">Nothing published yet.</p> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>When</th><th>By</th><th>What</th><th>Title</th><th /></tr></thead>
            <tbody>{d.versions.map((v) => <tr key={v.id}>
              <td className="small nowrap">{when(v.ts)}</td><td className="small">{v.by}</td><td className="small">{v.note}</td>
              <td className="small">{v.title}</td>
              <td className="actions"><button className="link small" disabled={busy}
                onClick={() => run(() => api.adminLearnRestore(slug, v.id), "Version put into the draft. Publish it to make it live.")}>Restore as draft</button></td>
            </tr>)}</tbody>
          </table></div>
        )}
      </>}
    </section>
  );
}

export default function LearnAdmin() {
  const [data, setData] = useState(null);
  const [msg, setMsg] = useState("");
  const [open, setOpen] = useState(null);            // a slug, "" for a new article, null for the list
  const load = useCallback(() => api.adminLearnArticles().then(setData).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!data) return msg ? <p className="err">{msg}</p> : <p className="muted">Loading…</p>;
  if (open !== null) return <div className="admin-section"><Editor key={open || "new"} slug={open} categories={data.categories}
    onChanged={load} onClose={() => setOpen(null)} /></div>;
  return (
    <div className="admin-section">
      <section className="panel">
        <div className="panel-head">
          <h2>Learn articles <span className="count">{data.articles.length}</span></h2>
          <button className="btn btn-primary btn-sm" onClick={() => setOpen("")}>New article</button>
        </div>
        <p className="hint">Guides under Learn &amp; Resources. Published articles appear on the site, in the sitemap and in search
          data at once. Edit an article from the code to replace it.</p>
        {msg && <p className="err" role="alert">{msg}</p>}
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Article</th><th>Category</th><th>Status</th><th>Changed</th><th /></tr></thead>
          <tbody>{data.articles.map((a) => <tr key={a.slug}>
            <td><b className="block">{a.title}</b><small className="muted"><code>{a.path}</code>{a.in_code && " · in code"}</small></td>
            <td className="small">{a.category}</td>
            <td className="small nowrap"><span className={`tag ${a.status === "code" ? "" : "on"}`}>{STATUS[a.status]}</span></td>
            <td className="small nowrap">{when(a.updated)}</td>
            <td className="actions"><button className="link small" onClick={() => setOpen(a.slug)}>Edit</button></td>
          </tr>)}</tbody>
        </table></div>
      </section>
    </div>
  );
}
