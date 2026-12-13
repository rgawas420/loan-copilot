// Admin > Traffic (TRAFFIC.md): every page tells the server it was opened (POST /api/traffic/hit). The server keeps
// no cookie and no IP for it. Its answer carries the Google Analytics ID an admin saved; Google's script is loaded
// only after the visitor accepts the cookie banner (consent.jsx), and never in automated browsers.

const CONSENT_KEY = "9p_analytics";            // "granted" or "denied"; no value = not asked yet
let gaId = "";
let lastPath = "";
const listeners = new Set();

/** The page as the reports group it: path, plus the workspace screen ("/copilot#/c"), never ids or queries. */
export function currentPath() {
  const path = window.location.pathname.replace(/\/$/, "") || "/";
  const screen = window.location.hash.startsWith("#/") ? window.location.hash.slice(2).split(/[/?]/)[0] : "";
  return screen ? `${path}#/${screen}` : path;
}

export function consent() {
  try { return localStorage.getItem(CONSENT_KEY) || ""; } catch { return ""; }
}

/** Accept ("granted") or decline ("denied") analytics cookies; "" asks again. */
export function setConsent(value) {
  try {
    if (value) localStorage.setItem(CONSENT_KEY, value); else localStorage.removeItem(CONSENT_KEY);
  } catch { /* private mode: the choice lasts this page */ }
  if (value === "granted") loadGa();
  notify();
}

/** The banner's state: whether Google Analytics is set up, and the visitor's choice. */
export function analyticsState() {
  return { ga: gaId, consent: consent() };
}

export function onAnalyticsChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function notify() {
  listeners.forEach((listener) => listener(analyticsState()));
}

function loadGa() {
  if (!gaId || window.__9pGa || consent() !== "granted") return;
  window.__9pGa = true;
  window.dataLayer = window.dataLayer || [];
  window.gtag = function gtag() { window.dataLayer.push(arguments); }; // eslint-disable-line prefer-rest-params
  if (gaId.startsWith("GTM-")) {
    // A GTM- ID is either a Tag Manager container or a GA4 "Google tag" (Google now hands those out with a
    // GTM- ID too, with gtag('js') in the snippet). Starting both ways serves either kind.
    window.dataLayer.push({ "gtm.start": Date.now(), event: "gtm.js" });
    window.gtag("js", new Date());
    const tag = document.createElement("script");
    tag.async = true;
    tag.src = `https://www.googletagmanager.com/gtm.js?id=${encodeURIComponent(gaId)}`;
    document.head.appendChild(tag);
    return;
  }
  window.gtag("js", new Date());
  window.gtag("config", gaId, { page_location: window.location.origin + currentPath() });
  const script = document.createElement("script");
  script.async = true;
  script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(gaId)}`;
  document.head.appendChild(script);
}

function send() {
  const path = currentPath();
  if (path === lastPath) return;
  const first = !lastPath;
  lastPath = path;
  const params = new URLSearchParams(window.location.search);
  let tz = "";
  try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { /* old browsers */ }
  fetch("/api/traffic/hit", {
    method: "POST", credentials: "same-origin", keepalive: true, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      path, referrer: first ? document.referrer : window.location.origin + "/",
      utm_source: params.get("utm_source") || "", utm_campaign: params.get("utm_campaign") || "",
      tz, lang: navigator.language || "", width: window.screen?.width || null,
    }),
  }).then((r) => (r.ok ? r.json() : null)).then((data) => {
    if (data && data.ga !== gaId) {
      gaId = data.ga || "";
      loadGa();
      notify();
    }
  }).catch(() => {});
  if (!first && window.__9pGa) {               // a workspace screen opened without a page load
    if (gaId.startsWith("GTM-")) window.dataLayer.push({ event: "virtual_page_view", page_path: path, page_location: window.location.origin + path });
    else window.gtag("event", "page_view", { page_location: window.location.origin + path });
  }
}

/** Count this page and every workspace screen opened after it. */
export function startTraffic() {
  if (typeof window === "undefined" || navigator.webdriver) return;
  send();
  window.addEventListener("hashchange", send);
  window.addEventListener("popstate", send);
}
