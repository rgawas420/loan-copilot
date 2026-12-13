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

## How a change goes live
1. Edit, then **Save draft**. Nothing changes on the site yet.
2. **Publish draft**. The next page view shows it (other server workers within 5 seconds). No rebuild or deploy.
3. **Discard draft** throws away an unpublished draft. **Reset to the page's own text** removes all edits.
4. **Version history** lists every publish and reset; **Restore as draft** puts an old version back into the draft,
   to publish again.

Every action is in Admin > Activity.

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
