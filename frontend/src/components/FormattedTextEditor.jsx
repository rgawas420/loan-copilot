import { useEffect, useRef, useState } from "react";
import "./seoAdmin.css";

// The text editor of Admin > SEO page sections and Admin > Learn articles: a textarea with a formatting toolbar and
// a live preview. The preview HTML comes from the server (app/services/seo_blocks.py), which escapes everything typed.

const TOOLS = [
  ["B", "Bold", (sel) => `**${sel || "bold text"}**`],
  ["Link", "Link", (sel) => `[${sel || "link text"}](https://)`],
  ["H3", "Subheading", (sel) => `\n### ${sel || "Subheading"}\n`],
  ["•", "Bullet list", (sel) => `\n- ${sel || "Item"}\n- Item\n`],
  ["1.", "Numbered list", (sel) => `\n1. ${sel || "First step"}\n2. Next step\n`],
  ["Term", "Term list", (sel) => `\n- **${sel || "Term"}:** explanation\n- **Term:** explanation\n`],
  ["Table", "Table", () => "\n| Heading | Heading |\n|---|---|\n| Row | Cell |\n"],
  ["Note", "Note", (sel) => `\n> ${sel || "A note"}\n`],
];
const SECTION_TOOL = ["H2", "Section heading", (sel) => `\n## ${sel || "Section heading"}\n`];

/** text / onChange: the text. preview(text) -> Promise<{ html }>. sections: offer "## Section heading" (articles).
 * onError(message | ""): whether the text can be saved. */
export default function FormattedTextEditor({ text, onChange, preview, sections = false, onError, label = "Text", rows = 16 }) {
  const [shown, setShown] = useState({ html: "", error: "" });
  const area = useRef(null);
  useEffect(() => {
    const timer = setTimeout(() => preview(text)
      .then((r) => { setShown({ html: r.html, error: "" }); onError?.(""); })
      .catch((e) => { setShown((p) => ({ ...p, error: e.message })); onError?.(e.message); }), 300);
    return () => clearTimeout(timer);
  }, [text, preview]);   // eslint-disable-line react-hooks/exhaustive-deps
  function tool(make) {
    const el = area.current;
    const [start, end] = [el.selectionStart, el.selectionEnd];
    const piece = make(text.slice(start, end));
    onChange(text.slice(0, start) + piece + text.slice(end));
    requestAnimationFrame(() => { el.focus(); el.selectionStart = el.selectionEnd = start + piece.length; });
  }
  return <>
    <div className="seo-tools" role="toolbar" aria-label="Formatting">
      {(sections ? [SECTION_TOOL, ...TOOLS] : TOOLS).map(([mark, name, make]) => <button type="button" key={name} title={name}
        aria-label={name} className="btn btn-ghost btn-sm" onClick={() => tool(make)}>{mark}</button>)}
    </div>
    <div className="seo-section-grid">
      <textarea ref={area} rows={rows} value={text} onChange={(e) => onChange(e.target.value)} aria-label={label} spellCheck />
      <div className="seo-preview" aria-label="Preview">
        {shown.error ? <p className="err" role="alert">{shown.error}</p> : null}
        <div dangerouslySetInnerHTML={{ __html: shown.html }} />
      </div>
    </div>
    <p className="hint">An empty line starts a new paragraph.{sections && <> <code>## </code> starts a section with a heading.</>} Lines
      starting with <code>- </code> make a list, <code>1. </code> numbered steps, <code>- **Term:** text</code> a term list,
      <code> |</code> a table (first row = headings), <code>&gt; </code> a note, <code>### </code> a subheading. Rates, fees and
      figures must be ones you can source.</p>
  </>;
}
