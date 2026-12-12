import { createContext, memo, useContext, useMemo, useState } from "react";
import hljs from "highlight.js/lib/core";
import bash from "highlight.js/lib/languages/bash";
import css from "highlight.js/lib/languages/css";
import java from "highlight.js/lib/languages/java";
import javascript from "highlight.js/lib/languages/javascript";
import json from "highlight.js/lib/languages/json";
import python from "highlight.js/lib/languages/python";
import sql from "highlight.js/lib/languages/sql";
import typescript from "highlight.js/lib/languages/typescript";
import xml from "highlight.js/lib/languages/xml";
import yaml from "highlight.js/lib/languages/yaml";
import Icon from "./Icon.jsx";
import { parseBlocks } from "../markdownBlocks.js";

// Markdown for AI answers, rendered progressively while the answer streams in.
// The text is split into blocks and each block is memoised, so only the block being written re-renders.
// Builds React elements only; the one HTML string (code highlighting) comes from highlight.js, which escapes it.

for (const [name, lang] of Object.entries({ bash, css, java, javascript, json, python, sql, typescript, xml, yaml })) {
  hljs.registerLanguage(name, lang);
}
const ALIAS = { js: "javascript", jsx: "javascript", ts: "typescript", tsx: "typescript", sh: "bash", shell: "bash",
  html: "xml", py: "python", yml: "yaml", console: "bash" };
const COLLAPSE_LINES = 40;

// ---------------------------------------------------------------- blocks (../markdownBlocks.js)
export { parseBlocks };

// ---------------------------------------------------------------- inline
const INLINE = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\[[^\]\n]+\]\((?:https?:\/\/|mailto:)[^)\s]+\)|\[[^\]\n]{1,140}\](?!\()|\*[^*\s][^*\n]*\*|(?<![\w])_[^_\s][^_\n]*_(?![\w])|https?:\/\/[^\s)<>\]]+)/g;

// onCite("S1"): set by an answer whose sources can be opened (admins), so each [S1] opens its passage.
const CiteContext = createContext(null);

export function Inline({ text }) {
  const onCite = useContext(CiteContext);
  const parts = (text || "").split(INLINE);
  return parts.map((p, i) => {
    if (onCite && /^\[[SD]\d+\]$/.test(p)) {          // [S#] knowledge base, [D#] Document Chat
      const ref = p.slice(1, -1);
      return <button key={i} type="button" className="cite cite-link" onClick={() => onCite(ref)}
                     title={`Show source ${ref}`} aria-label={`Show source ${ref}`}>{ref}</button>;
    }
    if (!p) return null;
    if (/^`[^`]+`$/.test(p)) return <code key={i}>{p.slice(1, -1)}</code>;
    if (/^(\*\*|__).+(\*\*|__)$/.test(p)) return <strong key={i}><Inline text={p.slice(2, -2)} /></strong>;
    const link = p.match(/^\[([^\]]+)\]\(((?:https?:\/\/|mailto:)[^)\s]+)\)$/);
    if (link) return <a key={i} href={link[2]} target="_blank" rel="noopener noreferrer">{link[1]}</a>;
    if (/^\[[^\]]+\]$/.test(p)) return <span key={i} className="cite">{p.slice(1, -1)}</span>;
    if (/^(\*[^*].*\*|_[^_].*_)$/.test(p)) return <em key={i}>{p.slice(1, -1)}</em>;
    if (/^https?:\/\//.test(p)) return <a key={i} href={p} target="_blank" rel="noopener noreferrer">{p}</a>;
    return <Figures key={i} text={p} />;
  });
}

// Key figures stand out (amounts, crore / lakh, percentages, scores out of 100): display only; the text is unchanged.
// Never a bare number (a phone number, a PIN, a year stays plain).
const FIGURE = /(₹\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:crores?|cr|lakhs?|lac|k)\b)?|\b\d+(?:\.\d+)?\s?(?:crores?|lakhs?)\b|\b\d+(?:\.\d+)?\s?%(?:\s?(?:p\.a\.|per annum))?|\b\d{1,3}\/100\b)/gi;

function Figures({ text }) {
  const parts = text.split(FIGURE);
  if (parts.length === 1) return text;
  return parts.map((p, i) => (i % 2 ? <span key={i} className="md-num">{p}</span> : p || null));
}

// ---------------------------------------------------------------- table cells: statuses as badges, gaps muted
const STATUS = [
  [/^(not eligible|not suitable|fails?|rejected|no)\b/i, "bad"],
  [/^(not verified|unverified|not checked)\b/i, "muted"],
  [/^(conditional|tentative|borderline|partly eligible|partial|pending)\b/i, "warn"],
  [/^(eligible|suitable|matches|verified|yes|pass(es)?)\b/i, "ok"],
];
const GAP = /^(not in policy data|not provided|not stated|not available|not known|n\/a|—|-|–)\.?$/i;
const DIFFER = /\s*\((?:values differ: confirm)\)/i;

function Cell({ text }) {
  const t = (text || "").trim();
  if (GAP.test(t)) return <span className="md-na">{t}</span>;
  for (const [rx, tone] of STATUS) {
    const m = t.match(rx);
    if (m && t.length <= 60) {
      const rest = t.slice(m[0].length).replace(/^[\s,:;–-]+/, "");
      return <><span className={`md-badge ${tone}`}>{m[0]}</span>{rest && <> <Inline text={rest} /></>}</>;
    }
  }
  if (DIFFER.test(t)) {
    const [main] = t.split(DIFFER);
    return <><Inline text={main} /> <span className="md-differ" title="Different values in the policies: confirm with the RM">values differ</span></>;
  }
  return <Inline text={t} />;
}

const Lines = ({ text }) => text.split("\n").map((l, i) => <span key={i}>{i > 0 && <br />}<Inline text={l} /></span>);

// ---------------------------------------------------------------- code
function CodeBlock({ lang, code, open }) {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const language = ALIAS[lang] || lang;
  const html = useMemo(() => {
    try {
      if (language && hljs.getLanguage(language)) return hljs.highlight(code, { language, ignoreIllegals: true }).value;
      if (!open && code.length < 20000) return hljs.highlightAuto(code).value;    // only once it is complete
    } catch { /* fall back to plain text */ }
    return null;
  }, [code, language, open]);
  const lines = code.split("\n").length;
  const collapsible = !open && lines > COLLAPSE_LINES;
  const copy = () => navigator.clipboard?.writeText(code).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1600); });
  return (
    <div className={`code-block${collapsible && !expanded ? " collapsed" : ""}`}>
      <div className="code-head">
        <span>{lang || "code"}</span>
        <button type="button" className="code-copy" onClick={copy} aria-label={copied ? "Copied" : "Copy code"} disabled={open}>
          <Icon name={copied ? "check" : "copy"} size={14} />{copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>{html != null ? <code className="hljs" dangerouslySetInnerHTML={{ __html: html }} /> : <code>{code}</code>}</pre>
      {collapsible && (
        <button type="button" className="code-more" onClick={() => setExpanded((e) => !e)}>
          {expanded ? "Show less" : `Show all ${lines} lines`}
        </button>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- block renderer (memoised)
const Cursor = () => <span className="cursor" aria-hidden="true" />;

// tail: this is the block being written, so the streaming cursor goes at the end of its text.
const Block = memo(function Block({ b, tail }) {
  const cur = tail ? <Cursor /> : null;
  switch (b.type) {
    case "code": return <><CodeBlock lang={b.lang} code={b.code} open={b.open} />{cur}</>;
    case "h": { const H = `h${b.level}`; return <H className="md-h"><Inline text={b.text} />{cur}</H>; }
    case "hr": return <><hr />{cur}</>;
    case "quote": return <blockquote><Lines text={b.text} />{cur}</blockquote>;
    case "table": {
      const st = (j) => (b.aligns[j] ? { textAlign: b.aligns[j] } : undefined);
      const n = b.head.length;
      const kv = n === 2 && /^(field|particular|item|detail|parameter)s?$/i.test((b.head[0] || "").trim());   // label | value
      const lead = b.head.findIndex((h) => /^(lender|bank|lender \/ program|program)$/i.test((h || "").trim()));
      const cls = ["md-table", kv ? "md-kv" : "", n >= 6 ? "md-wide" : "", lead >= 0 ? `md-lead-${lead}` : ""]
        .filter(Boolean).join(" ");
      return (
        <div className={cls}>
          <table>
            <thead><tr>{b.head.map((c, j) => <th key={j} style={st(j)}><Inline text={c} /></th>)}</tr></thead>
            <tbody>{b.rows.map((r, ri) => <tr key={ri}>{r.map((c, j) => <td key={j} style={st(j)}><Cell text={c} /></td>)}</tr>)}</tbody>
          </table>
          {cur}
        </div>
      );
    }
    case "ul": case "ol": {
      if (!tail && b.items.length > LIST_SHOW + 1) return <LongList b={b} />;
      const L = b.type;
      return (
        <L start={b.type === "ol" && b.items[0]?.start > 1 ? b.items[0].start : undefined}>
          {b.items.map((it, j) => {
            const last = j === b.items.length - 1;
            return (
              <li key={j}><Inline text={it.text} />{last && !it.children.length && cur}
                {it.children.length > 0 && (
                  <ul>{it.children.map((c, k) => (
                    <li key={k}><Inline text={c} />{last && k === it.children.length - 1 && cur}</li>
                  ))}</ul>
                )}
              </li>
            );
          })}
        </L>
      );
    }
    default: {
      // a paragraph that opens with a bold statement is the answer's main point: shown as a highlighted box
      const key = /^\*\*[^*\n]{8,220}\*\*/.test(b.text.trim());
      return <p className={key ? "md-key" : undefined}><Lines text={b.text} />{cur}</p>;
    }
  }
}, (a, b) => a.tail === b.tail && JSON.stringify(a.b) === JSON.stringify(b.b));

// ---------------------------------------------------------------- long lists and sections (finished answers only)
const LIST_SHOW = 6;

function LongList({ b }) {
  const [all, setAll] = useState(false);
  const L = b.type;
  const items = all ? b.items : b.items.slice(0, LIST_SHOW);
  return (
    <>
      <L start={b.type === "ol" && b.items[0]?.start > 1 ? b.items[0].start : undefined}>
        {items.map((it, j) => (
          <li key={j}><Inline text={it.text} />
            {it.children.length > 0 && <ul>{it.children.map((c, k) => <li key={k}><Inline text={c} /></li>)}</ul>}
          </li>
        ))}
      </L>
      <button type="button" className="md-more" onClick={() => setAll((x) => !x)} aria-expanded={all}>
        {all ? "Show fewer" : `Show all ${b.items.length}`}
      </button>
    </>
  );
}

// Sections a reader rarely needs first start folded (still one click away). "Lender policy details" and "Other
// details to collect" come from the natural answer layout (NATURAL_ANSWERS=on, app/rag/profile.py).
const FOLDED = /^(sources?( and verification status)?|verification status|references|lender policy details|other details to collect|customer profile on record)$/i;

function Section({ head, blocks }) {
  const title = (head.text || "").replace(/[*_`]/g, "").trim();
  const [open, setOpen] = useState(!FOLDED.test(title));
  const H = `h${head.level}`;
  return (
    <section className={`md-sec${open ? "" : " folded"}`}>
      <H className="md-h md-sec-h">
        <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          <Icon name="chevron" size={15} className="md-sec-chev" /><Inline text={head.text} />
        </button>
      </H>
      {open && blocks.map((b, i) => <Block key={i} b={b} tail={false} />)}
    </section>
  );
}

/** Group a finished answer's blocks under its section headings (# / ## / ###), when it has several. */
function sections(blocks) {
  // the parser renders "#" as h2 ... "###" as h4
  const heads = blocks.filter((b) => b.type === "h" && b.level <= 4);
  if (heads.length < 3) return null;
  const out = [{ head: null, blocks: [] }];
  for (const b of blocks) {
    if (b.type === "h" && b.level <= 4) out.push({ head: b, blocks: [] });
    else out[out.length - 1].blocks.push(b);
  }
  return out;
}

export default function Markdown({ text, streaming = false, onCite = null }) {
  // Some models cite with full-width brackets (【S1】), labels ([Source: S1]) or spaces ([ S1 ]); show them as [S1].
  const blocks = useMemo(() => parseBlocks((text || "")
    .replace(/【\s*([SAWD]\d+)[^】]{0,20}】/g, "[$1]")
    .replace(/\[\s*sources?\s*:\s*([SAWD]\d+(?:\s*(?:,|;|and|&)\s*[SAWD]\d+)*)\s*\]/gi,
             (_, refs) => refs.match(/[SAWD]\d+/gi).map((r) => `[${r.toUpperCase()}]`).join(""))
    .replace(/\[\s+([SAWD]\d+)\s*\]|\[([SAWD]\d+)\s+\]/g, (_, a, b) => `[${a || b}]`)), [text]);
  const grouped = useMemo(() => (streaming ? null : sections(blocks)), [blocks, streaming]);
  return (
    <CiteContext.Provider value={onCite}>
      <div className={`md${streaming ? " streaming" : ""}${grouped ? " md-sectioned" : ""}`}>
        {grouped ? grouped.map((g, i) => (g.head
          ? <Section key={i} head={g.head} blocks={g.blocks} />
          : g.blocks.map((b, j) => <Block key={`${i}-${j}`} b={b} tail={false} />)))
          : blocks.map((b, i) => <Block key={i} b={b} tail={streaming && i === blocks.length - 1} />)}
        {streaming && blocks.length === 0 && <Cursor />}
      </div>
    </CiteContext.Provider>
  );
}
