// Build-time rendering of the public Marketplace (SEO_ADMIN_PROMPT.md stage 1). `npm run build` bundles this file for
// Node (vite build --ssr) and scripts/seo-build.mjs calls render() for every page, writing the HTML to
// dist/prerender/. The server puts that HTML inside #root, so the first response already holds the page's text.
// Rendered signed out and without Admin > SEO edits: the server swaps the published H1 and FAQs in when it serves it.
import { prerender } from "react-dom/static";
import Marketplace from "./Marketplace.jsx";

export { marketplacePages, structuredData } from "./seo.js";
export { articles } from "./articles.js";      // the Learn articles in code: Admin > Learn starts from them

/** The HTML of one Marketplace page, as the browser app first draws it for a signed-out visitor. */
export async function render(path) {
  // prerender() waits for lazy page code, but React writes a finished Suspense block bigger than progressiveChunkSize
  // (about 12 KB) as a hidden block plus a script that moves it in. An unlimited size keeps every page's text inline.
  const { prelude } = await prerender(<Marketplace path={path} signedIn={false} />, { progressiveChunkSize: Infinity });
  const html = await new Response(prelude).text();
  if (/<template|\$RC|hidden id="S:/.test(html)) throw new Error(`${path} still has a loading placeholder`);
  return html;
}
