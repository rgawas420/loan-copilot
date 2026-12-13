import { createContext, useContext } from "react";

// Admin > SEO edits for the page being shown (SEO_ADMIN_PROMPT.md stage 1). The server puts the published edits for
// this path into the HTML as <script id="mp-seo" type="application/json">; every Marketplace page is a full page
// load, so the edits always belong to the current path. Pages render their H1 with <H1> and their FAQs with
// <FaqItems>, so an admin's H1 and FAQs replace the code's text; with no edits the code's text is shown.
// The wrappers carry data-seo-* markers: the server swaps the same edits into the pre-rendered HTML.

export const SeoContext = createContext(null);

/** The published edits the server embedded for this page, or null. */
export function readSeoOverrides() {
  if (typeof document === "undefined") return null;
  const node = document.getElementById("mp-seo");
  if (!node) return null;
  try { return JSON.parse(node.textContent) || null; } catch { return null; }
}

/** The page's H1: the admin's text when there is one, otherwise the page's own. */
export function H1({ children, ...props }) {
  const seo = useContext(SeoContext);
  return <h1 data-seo-h1="" {...props}>{seo?.h1 ? seo.h1 : children}</h1>;
}

/** The FAQ list after an admin's edits: their questions added after the page's own, or in place of them. */
export function useFaq(items) {
  const seo = useContext(SeoContext);
  const extra = seo?.faq?.length ? seo.faq : null;
  if (!extra) return items;
  return seo.faq_mode === "replace" ? extra : [...items, ...extra];
}

/** The FAQ <details> of a page, with the admin's edits applied. */
export function FaqItems({ items }) {
  const faq = useFaq(items);
  return <div className="mp-faq-items" data-seo-faq="">
    {faq.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
  </div>;
}

// Stage 2: page sections and the intro paragraph. An admin's section is HTML the server made from their text
// (app/services/seo_blocks.py: only headings, paragraphs, lists, term lists, tables, notes, bold and safe links, with
// every character escaped), so the browser app shows it as it is. The section's own element (and its class) stays,
// so the page's styles apply; an admin's section replaces the heading and the body together.

/** An editable section of a page: `as` is the element (section by default), block its name, unique on the page;
 * other props (id, className) go on the element. */
export function Editable({ as: Tag = "section", block, label, children, ...props }) {
  const seo = useContext(SeoContext);
  const html = seo?.blocks?.[block]?.html;
  const marks = { "data-seo-block": block, "data-seo-label": label, ...props };
  return html ? <Tag {...marks} dangerouslySetInnerHTML={{ __html: html }} /> : <Tag {...marks}>{children}</Tag>;
}

/** The page's intro paragraph (under the H1): the admin's plain text when there is one. */
export function Intro({ children, ...props }) {
  const seo = useContext(SeoContext);
  return <p data-seo-text="intro" {...props}>{seo?.texts?.intro ? seo.texts.intro : children}</p>;
}

/** A section's id on its page: its anchor id when it has one, otherwise its heading in lower case with dashes. */
export const sectionId = (anchor, title) => anchor || String(title).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

// Stage 3: Learn articles written in Admin > Learn articles. On every Learn page the server embeds
// <script id="mp-learn" type="application/json">: { articles: [cards of the published ones], article: the one on this
// page }. An article's html is made by the server from the admin's text (escaped), like a page section.
export const LearnContext = createContext(null);

/** The Learn articles the server embedded for this page, or null. */
export function readLearn() {
  if (typeof document === "undefined") return null;
  const node = document.getElementById("mp-learn");
  if (!node) return null;
  try { return JSON.parse(node.textContent) || null; } catch { return null; }
}
