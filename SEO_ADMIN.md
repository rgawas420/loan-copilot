# Admin > SEO: editing the Marketplace pages' search text

For admins. The public Marketplace pages (9paisa.com, `/` and `/marketplace/...`) are listed under
**Admin > Content > SEO**.

## What you can change per page
| Field | What it does | Aim for |
|---|---|---|
| Title | The blue link in Google and the browser tab | 30–60 characters, main keyword first, ends with "| 9paisa" |
| Meta description | The grey text under the link | 70–160 characters, says what the page helps with |
| H1 heading | The page's main heading | One clear sentence with the keyword |
| FAQs | Added after the page's own, or shown instead of them | Short, exact answers that hold for every lender |
| Hide from search | `noindex`; the page also leaves the sitemap | Only for pages you do not want found |
| Social preview image | The picture WhatsApp / LinkedIn previews show | https:// link or a path on this site, 1200 × 630 |

Empty fields keep the page's own text from the code (shown greyed in the form).

### Intro paragraph and page sections
- **Intro paragraph**: the paragraph under the main heading, as plain text (most pages).
- **Page sections**: on the loan pages, the calculator guides and the personal loan eligibility guide, the sections
  that hold only words ("What is…", eligibility, documents, rates, how to apply, fees, tips…). **Edit** opens the
  section's heading and text, starting from what the page shows now, with a live preview. **Keep in the draft**, then
  save and publish the draft as usual. **Use the page's own** drops your version of that section.
- Sections with cards, timelines, calculators or computed tables (for example the salary table) stay as the code has
  them, so their figures always match the calculator.

Section text formatting (the toolbar inserts these):

| Write | Shows as |
|---|---|
| a line of text (an empty line starts a new paragraph) | paragraph |
| `### Subheading` | smaller heading |
| `- item` | bullet list |
| `1. step` | numbered steps |
| `- **Term:** explanation` (every item) | term list, as on the loan pages |
| `\| Heading \| Heading \|` then rows `\| Row \| Cell \|` | table (first row = headings) |
| `> text` | note box |
| `**bold**`, `[text](https://...)` or `[text](/marketplace/...)` | bold, link |

Only https:// links, paths on this site and #anchors are accepted. Everything typed is shown as text, never as code.

## How a change goes live
1. Edit, then **Save draft**. Nothing changes on the site yet.
2. **Publish draft**. The next page view shows it (other server workers within 5 seconds). No rebuild or deploy.
3. **Discard draft** throws away an unpublished draft. **Reset to the page's own text** removes all edits.
4. **Version history** lists every publish and reset; **Restore as draft** puts an old version back into the draft,
   to publish again.

Every action is in Admin > Activity.

## Health (Admin > SEO > Health)
A report on every public page, read as search engines get it (published edits and articles included):
- **Fix now**: links to pages or #anchors that do not exist, a page without a title or H1, a page without text in its HTML.
- **Should fix**: titles outside 30–60 characters, descriptions outside 70–160, the same title or description on two
  pages, pages under 300 words.
- **To know**: pages not changed in 90 days (last publish here, or the build date), pages hidden from search.
Each line has **Open** and **Edit** (Learn articles are edited in their own tab). **Check again** after publishing.

## Settings (Admin > SEO > Settings)
- **Google Search Console / Bing Webmaster Tools**: add the site there, pick the "HTML tag" method, paste the tag here,
  save, then press Verify there. Then submit `https://9paisa.com/sitemap.xml` in both.
- **Default preview image**: the picture WhatsApp, LinkedIn and X show for pages without their own (1200 × 630).
- **X card** (large or small picture) and the site's **X handle**, only if it has a real account.
The sitemap gives a `lastmod` date only for pages changed here (published edits and articles).

## Warnings in the list
Title or description length, the same title or description as another page, pages under 300 words, and a missing H1.
They are advice, not blocks.

## Notes
- The server sends each page's full text in the HTML (pre-rendered when the frontend is built), so search engines see
  it without running JavaScript. A new page or new page text needs `npm run build` as before; the SEO edits do not.
- `SEO_CANONICAL_REDIRECT=true` (off by default) sends `/marketplace/...` opened on any other host (e.g.
  loan-guide.e-gp.in) to the same page on `PUBLIC_BASE_URL` with a permanent redirect. `/` is never redirected, so
  partners using the app on the old host stay signed in. Turn it on only once 9paisa.com is the address you want in
  Google.

# Admin > Learn articles

Guides under Learn & Resources (`/marketplace/learn/<address>`), in **Admin > Content > Learn articles**.

- **New article**: title, address (made from the title; fixed once the first draft is saved), category, summary
  (also the description in search results, 50–300 characters), the article text, optional FAQs, related tools and
  pages, author and reviewer.
- **Article text**: the same formatting as page sections, plus `## Heading` to start a section. Live preview beside it.
- **Edit an article from the code**: the editor starts from its current text. Your version replaces it on the site
  while it is published; **Unpublish** brings the code's version back.
- **Publish** puts it on the site at once: its page, first in the Learn list, in the sitemap, with Article and FAQ data
  for search engines. No rebuild or deploy.
- **Author / reviewer**: only real people who agreed to be named (tick the box). Empty shows "By 9paisa".
- Version history with **Restore as draft**; every action is in Admin > Activity.
