// The render check (SEO_ADMIN_PROMPT.md stage 4). Reads [{ path, seo, learn }] as JSON on stdin and writes the HTML
// React draws for each page with those Admin > SEO edits and Admin > Learn articles data, as JSON on stdout.
// tests/test_seo_render_parity.py compares it with the HTML the server patches for crawlers, so both show the same
// text, headings and links. Needs the SSR bundle: npm run build (dist-ssr/prerender.js).
import { fileURLToPath, pathToFileURL } from "node:url";

const ssr = await import(pathToFileURL(fileURLToPath(new URL("../dist-ssr/prerender.js", import.meta.url))).href);
let input = "";
for await (const chunk of process.stdin) input += chunk;
const out = [];
for (const { path, seo = null, learn = null } of JSON.parse(input)) out.push(await ssr.render(path, { seo, learn }));
process.stdout.write(JSON.stringify(out));
