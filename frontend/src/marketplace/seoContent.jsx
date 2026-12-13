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
