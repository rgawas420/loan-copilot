# Admin > Traffic

See who visits the website: visitors and page views per day, the pages they open, where they come from, their
devices, and the signed-in accounts that visited. Google Analytics can run alongside it for deeper reports.

## Switch it on

| Setting | Values | What it does |
|---|---|---|
| `TRAFFIC` | `off` (default) / `on` | `on`: every page view is counted. `off`: nothing is recorded; the tab shows a note. |
| `TRAFFIC_RETENTION_DAYS` | days, default 400 | Page views older than this are deleted. |

Set `TRAFFIC=on` in the server's `.env` and restart the app. Counting starts then: there is no earlier traffic to
show, because nothing was recorded before.

## What the tab shows

- **Date range** (Today, 7, 30, 90 days) and **Include admin visits** (off by default) scope everything below.
- **Tiles:** visitors, page views (each with the change against the previous period), pages per visitor,
  signed-in accounts, new sign-ups.
- **Visitors or page views per day:** hover for the day's numbers; "Show as table" lists every day.
- **Top pages, where visitors come from, devices, regions, browsers, operating systems, referring sites,
  campaigns.** "Where visitors come from" uses each visitor's first page of the day: Google, WhatsApp, Facebook,
  Direct (typed or bookmarked) and so on. A link with `?utm_source=whatsapp&utm_campaign=diwali` is credited to
  WhatsApp and shows under Campaigns.
- **On the site now:** visitors in the last 5 minutes and their pages (refreshes every minute).
- **Signed-in visitors:** every account that visited in the period, with page views, days active, last page and
  last seen. Click a row for that account's recent visits and most-opened pages.

## How visitors are counted

- Each page sends one request when it opens (`frontend/src/traffic.js` -> `POST /api/traffic/hit`), and one per
  workspace screen (New Chat, Document Chat, Admin...). Ids in addresses are never stored (`/copilot#/c/8f2a`
  is kept as `/copilot#/c`).
- **No cookie, no IP address.** A visitor is a code made from the IP, the browser and a random salt that changes
  every day and is deleted after two days. The same person on two days therefore counts as two visitors, and the
  code cannot be traced back to an IP.
- **Signed-in visits are kept with the account**, so admins can see who visited and what they opened.
- **Not counted:** search-engine crawlers, link-preview bots, monitoring tools and automated browsers.
- **Region** comes from the browser's time zone (Asia/Kolkata = India), not from the IP.

## Google Analytics (optional)

1. In Google Analytics, create a GA4 property for the site and add a **Web** data stream for its domain.
2. Copy the stream's **measurement ID** (`G-XXXXXXXXXX`) into Admin > Traffic > Google Analytics and save.
   **Google Tag Manager instead:** paste the container ID (`GTM-XXXXXXX`), or the whole snippet Google gives; the ID
   is picked out of it. Tag Manager itself measures nothing: in Tag Manager, add a **Google tag** with your GA4
   measurement ID to the container (trigger: All Pages) and **publish** the container. Workspace screens that open
   without a page load are pushed to the data layer as the event `virtual_page_view`.
   Do not paste Google's snippet into the site's HTML: it would load before the visitor accepts cookies.
3. Visitors then see a cookie banner. Google's script loads only for those who press **Accept**; "Cookie settings"
   in the Marketplace footer lets them change their mind. Clearing the ID removes the banner and stops Google.

Google's reports therefore cover only visitors who accepted; the counts in Admin > Traffic cover everyone.
For what people searched on Google before arriving, use Search Console (its verification code is in
Admin > SEO > settings).

## Code

- `app/services/traffic.py`: recording, sources and devices, reports, the measurement ID.
- `app/api/traffic.py`: `POST /api/traffic/hit` (public) and `/api/admin/traffic/*` (admins only).
- `frontend/src/traffic.js`, `frontend/src/consent.jsx`: the page-view request, the cookie banner, Google's script.
- `frontend/src/components/TrafficAdmin.jsx`: the tab.
- Tests: `tests/test_traffic.py`.
