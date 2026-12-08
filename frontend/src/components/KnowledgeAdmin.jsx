import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import Markdown from "./Markdown.jsx";
import Icon from "./Icon.jsx";

// Admin > Content > Knowledge Series (PARTNER_TOOLS_PROMPT.md Stage 2, app/api/tools.py admin_router). Admins write
// lessons in English, add Hindi / Marathi, and approve them: readers only ever see the last approved version, so an
// edit stays private until it is approved again. Published lessons are hidden, never deleted; drafts can be deleted.
// TOOL_KNOWLEDGE=admin: only admins read the series (a preview); on: every account with the permission.

const day = (t) => (t ? t.slice(0, 16).replace("T", " ") : "–");
const LANG_NAMES = { en: "English", hi: "Hindi", mr: "Marathi" };
const STATUS = { draft: "Draft", published: "Published", hidden: "Hidden" };
const FILTERS = [["", "All"], ["draft", "Drafts"], ["published", "Published"], ["hidden", "Hidden"], ["changed", "Edited since approval"]];
const blank = (topics, levels) => ({ topic: topics[0] || "", level: levels[0] || "", tools: [],
                                    texts: { en: { title: "", summary: "", body: "" } } });

function Editor({ lesson, meta, onSaved, onCancel }) {
  const [form, setForm] = useState(() => (lesson
    ? { topic: lesson.topic, level: lesson.level, tools: lesson.tools,
        texts: Object.fromEntries(Object.entries(lesson.texts).map(([k, v]) => [k, { title: v.title, summary: v.summary, body: v.body }])) }
    : blank(meta.topics, meta.levels)));
  const [lang, setLang] = useState("en");
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  const text = form.texts[lang];
  const setText = (k, v) => setForm((f) => ({ ...f, texts: { ...f.texts, [lang]: { ...(f.texts[lang] || {}), [k]: v } } }));
  const toggleTool = (id) => setForm((f) => ({ ...f, tools: f.tools.includes(id) ? f.tools.filter((x) => x !== id) : [...f.tools, id] }));

  async function save(e) {
    e.preventDefault();
    setBusy(true); setProblems([]);
    // a language that was there and is now cleared is sent as null: the translation is removed
    const texts = { ...form.texts };
    for (const l of meta.languages) {
      const t = texts[l];
      if (l !== "en" && t && !t.title.trim() && !t.summary.trim() && !t.body.trim()) texts[l] = lesson?.texts[l] ? null : undefined;
      if (texts[l] === undefined) delete texts[l];
    }
    try {
      const saved = lesson ? await api.adminKnowledgeSave(lesson.id, { ...form, texts }) : await api.adminKnowledgeCreate({ ...form, texts });
      onSaved(saved);
    } catch (x) { setProblems(x.data?.problems || [x.message]); } finally { setBusy(false); }
  }

  return (
    <form className="inline-form ai-editor kn-editor" onSubmit={save}>
      <h3>{lesson ? `Edit: ${lesson.texts.en?.title || lesson.slug}` : "New lesson"}</h3>
      <p className="hint">Loans only. Saving keeps a working copy; readers see it only after you approve it.
        Write figures that come from the app's own calculators; no lender's rates or offers.</p>
      <div className="form-grid">
        <label>Topic<select value={form.topic} onChange={(e) => setForm({ ...form, topic: e.target.value })}>
          {meta.topics.map((t) => <option key={t}>{t}</option>)}</select></label>
        <label>Level<select value={form.level} onChange={(e) => setForm({ ...form, level: e.target.value })}>
          {meta.levels.map((t) => <option key={t}>{t}</option>)}</select></label>
        <fieldset className="ai-picks kn-tools">
          <legend>Calculators to link ("Try the calculator")</legend>
          {meta.calculators.map((c) => (
            <label key={c.id}><input type="checkbox" checked={form.tools.includes(c.id)}
                                                           onChange={() => toggleTool(c.id)} /> {c.title}</label>))}
        </fieldset>
      </div>
      <div className="panel-tabs kn-langs" role="tablist" aria-label="Language">
        {meta.languages.map((l) => (
          <button key={l} type="button" role="tab" aria-selected={lang === l} className={lang === l ? "on" : ""} onClick={() => setLang(l)}>
            {LANG_NAMES[l] || l}{form.texts[l]?.title ? "" : l === "en" ? "" : " (none)"}
          </button>))}
      </div>
      <div className="form-grid">
        <label className="ai-wide">Title<input type="text" maxLength={120} value={text?.title || ""}
                                                onChange={(e) => setText("title", e.target.value)} /></label>
        <label className="ai-wide">Summary (one or two lines on the list)<input type="text" maxLength={300} value={text?.summary || ""}
                                                onChange={(e) => setText("summary", e.target.value)} /></label>
        <label className="ai-wide">Lesson (Markdown: **bold**, lists, | tables |)
          <textarea rows={14} maxLength={20000} value={text?.body || ""} onChange={(e) => setText("body", e.target.value)} /></label>
      </div>
      {lang !== "en" && <p className="hint">Leave all three empty to have no {LANG_NAMES[lang]} version: readers then get English.</p>}
      {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{p}</p>)}</div>}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
        <button type="button" className="btn btn-ghost btn-sm" aria-expanded={show} onClick={() => setShow(!show)}>
          {show ? "Hide preview" : "Preview this text"}</button>
      </div>
      {show && (
        <section className="ai-side kn-preview">
          <h3>{text?.title}</h3>
          {text?.summary && <p className="muted">{text.summary}</p>}
          <Markdown text={text?.body || "_Nothing written yet._"} />
        </section>)}
    </form>
  );
}

function Lesson({ x, first, last, busy, onEdit, onAct, onMove, onPreview }) {
  const [open, setOpen] = useState(false);
  const [hist, setHist] = useState(null);
  const [error, setError] = useState("");
  async function history() {
    setOpen(!open);
    if (!hist) api.adminKnowledgeVersions(x.id).then((d) => setHist(d.versions)).catch((e) => setError(e.message));
  }
  const title = x.texts.en?.title || x.slug;
  const canApprove = x.status === "draft" || x.changed;
  return (
    <article className="ai-rule kn-row">
      <h4>{title}
        <span className={`ai-chip${x.status === "published" ? " published" : ""}`}>{STATUS[x.status] || x.status}{x.version ? ` v${x.version}` : ""}</span>
        {x.changed && <span className="ai-chip shadow">Edited since approval</span>}
      </h4>
      <p className="ai-when">
        {x.topic} · {x.level}{x.tools.length > 0 && <> · Calculators: {x.tools.join(", ").toUpperCase()}</>}
        {" · "}Languages: {x.languages.map((l) => LANG_NAMES[l] || l).join(", ")}
        {" · "}Updated {day(x.updated)}{x.updated_by && x.updated_by !== "seed" ? ` by ${x.updated_by}` : ""}
        {x.published_by && <> · Approved by {x.published_by} on {day(x.published_at)}</>}
      </p>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row-gap">
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={onEdit}>Edit</button>
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={onPreview}>Preview</button>
        {canApprove && <button className="btn btn-primary btn-sm" disabled={busy}
          onClick={() => onAct("approve", `Approve "${title}"${x.version ? ` as v${x.version + 1}` : ""}? Readers see it from now on.`)}>Approve</button>}
        {x.status === "published" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => onAct("hide", `Hide "${title}" from readers? You can show it again.`)}>Hide</button>}
        {x.status === "hidden" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => onAct("show", `Show "${title}" to readers again (v${x.version})?`)}>Show</button>}
        {x.status === "draft" && !x.version && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => onAct("delete", `Delete the draft "${title}"? It is not brought back on restart.`)}>Delete draft</button>}
        {x.version > 0 && <button className="btn btn-ghost btn-sm" aria-expanded={open} onClick={history}>History</button>}
        <span className="kn-move">
          <button className="icon-btn subtle" disabled={busy || first} aria-label={`Move "${title}" up`} title="Move up"
                  onClick={() => onMove(-1)}><Icon name="chevron" size={16} className="kn-up" /></button>
          <button className="icon-btn subtle" disabled={busy || last} aria-label={`Move "${title}" down`} title="Move down"
                  onClick={() => onMove(1)}><Icon name="chevron" size={16} /></button>
        </span>
      </div>
      {open && (hist ? (
        <ul className="ai-history">{hist.map((h) => (
          <li key={h.version}>v{h.version}: approved {day(h.published_at)} by {h.published_by}: "{h.snapshot.texts.en?.title}"
            {" "}({Object.keys(h.snapshot.texts).map((l) => LANG_NAMES[l] || l).join(", ")})</li>))}
        </ul>) : <p className="hint">Loading…</p>)}
    </article>
  );
}

function Preview({ x, languages, onClose }) {
  const [lang, setLang] = useState("en");
  const [doc, setDoc] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setDoc(null);
    api.adminKnowledgePreview(x.id, lang).then(setDoc).catch((e) => setError(e.message));
  }, [x.id, lang]);
  return (
    <section className="panel kn-preview" aria-label="Preview">
      <div className="panel-head">
        <h3>Preview: the working copy, as a reader sees it</h3>
        <div className="panel-tabs" role="group" aria-label="Language">
          {languages.map((l) => <button key={l} type="button" className={lang === l ? "on" : ""} aria-pressed={lang === l}
                                        onClick={() => setLang(l)}>{LANG_NAMES[l] || l}</button>)}
          <button type="button" onClick={onClose}>Close</button>
        </div>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {doc ? (
        <>
          {doc.lang !== lang && <p className="hint">No {LANG_NAMES[lang]} text yet: a reader gets English.</p>}
          <h2 className="kn-title">{doc.title}</h2>
          <p className="muted">{doc.topic} · {doc.level}</p>
          <Markdown text={doc.body} />
        </>) : !error && <p className="hint">Loading…</p>}
    </section>
  );
}

export default function KnowledgeAdmin() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [editing, setEditing] = useState(null);           // a lesson, or "new"
  const [preview, setPreview] = useState(null);
  const [confirm, setConfirm] = useState(null);           // {what, fn}
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const load = useCallback(() => api.adminKnowledge().then(setData).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  if (error && !data) return <p className="err" role="alert">{error === "The Knowledge Series is not switched on."
    ? "The Knowledge Series is switched off (TOOL_KNOWLEDGE=off). Set it to admin to write and preview lessons." : error}</p>;
  if (!data) return <p className="hint">Loading…</p>;

  const lessons = data.lessons;
  const shown = lessons.filter((x) => !filter || (filter === "changed" ? x.changed : x.status === filter));
  const count = (s) => lessons.filter((x) => x.status === s).length;

  async function run(fn, done) {
    setBusy(true); setError(""); setNote("");
    try { await fn(); await load(); if (done) setNote(done); } catch (e) { setError(e.data?.problems?.join(" ") || e.message); }
    finally { setBusy(false); }
  }
  function act(x, action, what) {
    const fn = action === "delete" ? () => api.adminKnowledgeDelete(x.id) : () => api.adminKnowledgeAct(x.id, action);
    setConfirm({ what, fn, done: { approve: "Approved.", hide: "Hidden.", show: "Shown again.", delete: "Draft deleted." }[action] });
  }
  function move(x, step) {
    const ids = lessons.map((l) => l.id);
    const i = ids.indexOf(x.id), j = i + step;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    run(() => api.adminKnowledgeReorder(ids));
  }

  return (
    <div className="kn-admin">
      <p className="hint">
        {data.mode === "admin" ? "Mode: admin preview. Only admins see the series under Tools; partners and customers do not yet."
          : "Mode: on. Every account with the permission reads the published lessons under Tools."}
        {" "}{count("published")} published · {count("draft")} drafts · {count("hidden")} hidden.
        The {lessons.filter((x) => x.created_by === "seed").length} starter lessons came with the app as drafts:
        check each and approve it before readers see it.
      </p>
      {confirm && (
        <div className="row-gap" role="alertdialog" aria-label="Confirm">
          <span>{confirm.what}</span>
          <button className="btn btn-primary btn-sm" onClick={() => { const c = confirm; setConfirm(null); run(c.fn, c.done); }}>Yes</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setConfirm(null)}>Cancel</button>
        </div>)}
      {error && <p className="err" role="alert">{error}</p>}
      {note && <p className="ok-note" role="status">{note}</p>}
      {editing ? (
        <Editor lesson={editing === "new" ? null : editing} meta={data}
                onCancel={() => setEditing(null)}
                onSaved={(saved) => load().then(() => {
                  setEditing(null); setNote(`Saved "${saved.texts.en?.title}". Approve it to show it to readers.`);
                })} />
      ) : (
        <>
          <div className="row-gap kn-bar">
            <button className="btn btn-primary btn-sm" onClick={() => { setPreview(null); setNote(""); setEditing("new"); }}>
              <Icon name="plus" size={16} /> New lesson</button>
            <label className="kn-filter">Show<select value={filter} onChange={(e) => setFilter(e.target.value)}>
              {FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          </div>
          {preview && <Preview x={preview} languages={data.languages} onClose={() => setPreview(null)} />}
          {!shown.length && <p className="empty">No lessons here.</p>}
          {shown.map((x) => (
            <Lesson key={x.id} x={x} busy={busy} first={lessons[0].id === x.id} last={lessons[lessons.length - 1].id === x.id}
                    onEdit={() => { setPreview(null); setNote(""); setEditing(x); }} onPreview={() => setPreview(x)}
                    onAct={(action, what) => act(x, action, what)} onMove={(step) => move(x, step)} />))}
        </>
      )}
    </div>
  );
}
