import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";
import "./traffic-admin.css";

// Admin > Traffic (TRAFFIC.md): visitors and page views counted on this server, where they came from, what they
// opened, the signed-in accounts that visited, and the Google Analytics ID. One date range scopes everything.

const RANGES = [[1, "Today"], [7, "7 days"], [30, "30 days"], [90, "90 days"]];
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en-IN"));
const count = (n, one, many) => `${fmt(n)} ${n === 1 ? one : many}`;
const REGIONS = { "Asia/Kolkata": "India", "Asia/Calcutta": "India", "Asia/Dubai": "UAE", "Asia/Singapore": "Singapore",
  "Europe/London": "United Kingdom", "America/New_York": "USA (East)", "America/Los_Angeles": "USA (West)",
  "America/Chicago": "USA (Central)", "Australia/Sydney": "Australia", "Asia/Riyadh": "Saudi Arabia", "Asia/Qatar": "Qatar",
  "Asia/Kathmandu": "Nepal", "Asia/Dhaka": "Bangladesh", "Asia/Colombo": "Sri Lanka", "Europe/Berlin": "Germany", "Canada/Eastern": "Canada" };
const SCREENS = { "#/home": "Home", "#/c": "New Chat", "#/docs": "Document Chat", "#/admin": "Admin console", "#/tools": "Tools",
  "#/settings": "Settings", "#/billing": "Billing" };

/** A readable name for a page path ("/copilot#/c" -> "Workspace: New Chat"). */
function pageName(path) {
  if (path === "/") return "Marketplace home";
  const [base, screen] = path.split(/(?=#)/);
  if (screen) return `Workspace: ${SCREENS[screen] || screen.slice(2)}`;
  return base.replace(/^\/marketplace\/?/, "").replace(/[-/]/g, (m) => (m === "/" ? " › " : " ")).replace(/^\w/, (c) => c.toUpperCase()) || base;
}

function ago(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "Just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} d ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function Delta({ now, before, days }) {
  if (!before) return <span className="kpi-sub">{now ? "New this period" : `vs previous ${days} ${days === 1 ? "day" : "days"}`}</span>;
  const change = Math.round(((now - before) / before) * 100);
  const word = change > 0 ? "up" : change < 0 ? "down" : "no change";
  return <span className={`kpi-sub tr-delta ${change > 0 ? "up" : change < 0 ? "down" : ""}`}>
    <span aria-hidden="true">{change > 0 ? "▲" : change < 0 ? "▼" : "–"}</span> {change ? `${Math.abs(change)}% ${word}` : word} vs previous {days === 1 ? "day" : `${days} days`}
  </span>;
}

function Tile({ icon, label, value, children }) {
  return <div className="kpi">
    <div className="kpi-top"><span className="kpi-icon"><Icon name={icon} size={16} /></span><span className="kpi-label">{label}</span></div>
    <b className="kpi-value">{value ?? "–"}</b>
    {children}
  </div>;
}

const niceStep = (max) => {
  const raw = Math.max(1, max) / 4;
  const mag = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
};

/** Visitors (or page views) per day: one series, area wash, crosshair tooltip, a table view. */
function DailyChart({ series, metric }) {
  const [hover, setHover] = useState(null);
  const [table, setTable] = useState(false);
  const box = useRef(null);
  const [width, setWidth] = useState(760);
  useEffect(() => {            // draw at the box's own width, so the axis text keeps its size on a phone
    const node = box.current;
    if (!node || typeof ResizeObserver === "undefined") return undefined;
    const watch = new ResizeObserver(([entry]) => setWidth(Math.max(280, Math.round(entry.contentRect.width))));
    watch.observe(node);
    return () => watch.disconnect();
  }, []);
  const W = width, H = width < 500 ? 200 : 240, L = 40, R = 16, T = 26, B = 30;
  const values = series.map((d) => d[metric]);
  const step = niceStep(Math.max(...values, 1));
  const top = Math.max(step, Math.ceil(Math.max(...values, 1) / step) * step);
  const ticks = []; for (let v = 0; v <= top + 1e-9; v += step) ticks.push(Math.round(v));
  const x = (i) => L + (series.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (series.length - 1));
  const y = (v) => T + (H - T - B) * (1 - v / top);
  const line = series.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[metric]).toFixed(1)}`).join("");
  const area = `${line}L${x(series.length - 1).toFixed(1)},${y(0)}L${x(0).toFixed(1)},${y(0)}Z`;
  const label = (day, long) => new Date(`${day}T00:00:00`).toLocaleDateString(undefined, long ? { weekday: "short", day: "numeric", month: "short" } : { day: "numeric", month: "short" });
  const xLabels = series.length <= 1 ? [0] : [0, Math.floor((series.length - 1) / 2), series.length - 1];
  const last = series.length - 1;
  const name = metric === "visitors" ? "visitors" : "page views";
  function move(event) {
    const rect = box.current.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * W;
    const i = series.length === 1 ? 0 : Math.round(((px - L) / (W - L - R)) * (series.length - 1));
    setHover(Math.max(0, Math.min(series.length - 1, i)));
  }
  const tip = hover != null && {
    left: `${(x(hover) / W) * 100}%`, top: `${(y(series[hover][metric]) / H) * 100}%`,
    flip: x(hover) > W * 0.7,
  };
  return <>
    <div className="tr-chart" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${name} per day: ${series.map((d) => `${label(d.day)} ${d[metric]}`).join(", ")}`}
           onPointerMove={move} onPointerLeave={() => setHover(null)}>
        {ticks.map((v) => <g key={v} className="tr-gridline">
          <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} />
          <text x={L - 8} y={y(v) + 4} textAnchor="end">{v >= 10000 ? `${Math.round(v / 1000)}K` : fmt(v)}</text>
        </g>)}
        {xLabels.map((i) => <text key={i} className="tr-xlabel" x={x(i)} y={H - 8} textAnchor={i === 0 && series.length > 1 ? "start" : i === last && series.length > 1 ? "end" : "middle"}>{label(series[i].day)}</text>)}
        <path className="tr-area" d={area} />
        <path className="tr-line" d={line} />
        {hover != null && <line className="tr-cross" x1={x(hover)} x2={x(hover)} y1={T} y2={y(0)} />}
        <circle className="tr-dot" cx={x(hover ?? last)} cy={y(series[hover ?? last][metric])} r="5" />
        {hover == null && <text className="tr-end" x={x(last) - 8} y={y(series[last][metric]) - 12} textAnchor="end">{fmt(series[last][metric])}</text>}
      </svg>
      {tip && <div className={`tr-tip${tip.flip ? " flip" : ""}`} style={{ left: tip.left, top: tip.top }} role="status">
        <b>{fmt(series[hover][metric])}</b> <span>{series[hover][metric] === 1 ? name.replace(/s$/, "") : name}</span>
        <small>{label(series[hover].day, true)} · {metric === "visitors" ? count(series[hover].views, "page view", "page views") : count(series[hover].visitors, "visitor", "visitors")}</small>
      </div>}
    </div>
    <button type="button" className="btn btn-ghost btn-sm tr-table-toggle" aria-expanded={table} onClick={() => setTable((t) => !t)}>
      {table ? "Hide table" : "Show as table"}</button>
    {table && <div className="table-wrap"><table className="table">
      <thead><tr><th>Day</th><th className="num">Visitors</th><th className="num">Page views</th></tr></thead>
      <tbody>{[...series].reverse().map((d) => <tr key={d.day}><td>{label(d.day, true)}</td><td className="num">{fmt(d.visitors)}</td><td className="num">{fmt(d.views)}</td></tr>)}</tbody>
    </table></div>}
  </>;
}

/** A ranked list as bars: label, bar, number at the tip; hover or focus shows both counts. */
function BarList({ title, sub, rows, label = (n) => n, empty = "Nothing yet.", value = "visitors" }) {
  const [hover, setHover] = useState(null);
  const max = Math.max(1, ...rows.map((r) => r[value]));
  return <section className="panel tr-list">
    <div className="panel-head"><h2>{title}{sub && <span className="h-sub">{sub}</span>}</h2></div>
    {rows.length ? <ol>
      {rows.map((r, i) => <li key={r.name} tabIndex={0} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}
                              onFocus={() => setHover(i)} onBlur={() => setHover(null)} className={hover === i ? "on" : undefined}>
        <span className="tr-name" title={r.name}>{label(r.name)}</span>
        <span className="tr-bar"><span style={{ width: `${(r[value] / max) * 100}%` }} /></span>
        <b className="tr-num">{fmt(r[value])}</b>
        {hover === i && <span className="tr-row-tip" role="status">
          {count(r.visitors, "visitor", "visitors")}{r.views != null && ` · ${count(r.views, "page view", "page views")}`}
        </span>}
      </li>)}
    </ol> : <p className="empty">{empty}</p>}
  </section>;
}

function AccountVisits({ id, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { setData(null); api.adminTrafficAccount(id).then(setData).catch((e) => setError(e.message)); }, [id]);
  return <section className="panel tr-account">
    <div className="panel-head">
      <h2>{data ? data.user.name : "Visits"}{data?.user.email && <span className="h-sub">{data.user.email}</span>}</h2>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
    </div>
    {error && <p className="err" role="alert">{error}</p>}
    {!data && !error && <div className="skeleton" aria-busy="true" />}
    {data && <div className="tr-account-grid">
      <div>
        <h3>Most opened</h3>
        <ol className="tr-plain">{data.pages.map((p) => <li key={p.name}><span>{pageName(p.name)}</span><b>{fmt(p.views)}</b></li>)}</ol>
        <p className="tr-meta">Account created {data.user.created ? ago(data.user.created) : "–"}{data.user.last_login && ` · last sign-in ${ago(data.user.last_login)}`}</p>
      </div>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Page</th><th>From</th><th>Device</th><th className="num">When</th></tr></thead>
        <tbody>{data.visits.map((v, i) => <tr key={i}>
          <td title={v.path}>{pageName(v.path)}</td><td>{v.source}</td><td>{v.device} · {v.browser}</td>
          <td className="num" title={new Date(v.ts).toLocaleString()}>{ago(v.ts)}</td>
        </tr>)}</tbody>
      </table></div>
    </div>}
  </section>;
}

function Accounts({ rows, onOpen }) {
  const [q, setQ] = useState("");
  const shown = rows.filter((r) => `${r.name} ${r.email}`.toLowerCase().includes(q.trim().toLowerCase()));
  return <section className="panel">
    <div className="panel-head">
      <h2>Signed-in visitors <span className="h-sub">{fmt(rows.length)} accounts</span></h2>
      <input type="search" className="tr-search" placeholder="Search name or email" aria-label="Search accounts" value={q} onChange={(e) => setQ(e.target.value)} />
    </div>
    {shown.length ? <div className="table-wrap"><table className="table stack-table tr-accounts">
      <thead><tr><th>Account</th><th>Type</th><th className="num">Page views</th><th className="num">Days active</th><th>Last page</th><th className="num">Last seen</th></tr></thead>
      <tbody>{shown.map((r) => <tr key={r.id} tabIndex={0} onClick={() => onOpen(r.id)} onKeyDown={(e) => { if (e.key === "Enter") onOpen(r.id); }}>
        <td className="stack-full"><b>{r.name}</b><small>{r.email}</small></td>
        <td>{r.role === "admin" ? "Admin" : r.account_type ? r.account_type.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : "–"}</td>
        <td className="num">{fmt(r.views)}</td><td className="num">{fmt(r.days_active)}</td>
        <td>{pageName(r.last_page)}</td><td className="num" title={new Date(r.last_seen).toLocaleString()}>{ago(r.last_seen)}</td>
      </tr>)}</tbody>
    </table></div> : <p className="empty">{rows.length ? "No account matches." : "No signed-in visits in this period."}</p>}
  </section>;
}

function Analytics() {
  const [s, setS] = useState(null);
  const [ga, setGa] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { api.adminTrafficSettings().then((x) => { setS(x); setGa(x.ga_id); }).catch((e) => setMsg(e.message)); }, []);
  async function save(event) {
    event.preventDefault();
    try {
      const x = await api.adminTrafficSaveSettings({ ga_id: ga });
      setS(x); setGa(x.ga_id);
      setMsg(x.ga_id ? "Saved. Visitors see the cookie banner; Google counts those who accept." : "Removed. Google Analytics no longer loads.");
    } catch (e) { setMsg(e.message); }
  }
  return <section className="panel tr-ga">
    <div className="panel-head"><h2>Google Analytics and Search Console</h2></div>
    <form onSubmit={save} className="tr-ga-form">
      <label>GA4 measurement ID or Tag Manager ID
        <input type="text" value={ga} placeholder="G-XXXXXXXXXX or GTM-XXXXXXX" maxLength={2000} onChange={(e) => setGa(e.target.value)} />
      </label>
      <button type="submit" className="btn btn-primary btn-sm">Save</button>
    </form>
    {msg && <p className="tr-msg" role="status">{msg}</p>}
    <p className="tr-meta">{s?.ga_id ? <>{s.ga_id.startsWith("GTM-") ? "Google Tag Manager" : "Google Analytics"} (<b>{s.ga_id}</b>) is <b>on</b> for visitors who accept cookies.
      {s.ga_id.startsWith("GTM-") && " Add a Google tag (GA4) inside the container in Tag Manager and publish it, or nothing is measured."}</>
      : <>Not set up. Paste a GA4 measurement ID (G-...) or a Google Tag Manager container ID (GTM-...); a whole pasted snippet works too.</>}
      {" "}Google's reports cover only visitors who accept; the counts on this page cover everyone.</p>
    <p className="tr-links">
      <a href="https://analytics.google.com/" target="_blank" rel="noopener noreferrer">Open Google Analytics <span aria-hidden="true">↗</span></a>
      <a href="https://search.google.com/search-console" target="_blank" rel="noopener noreferrer">Open Search Console <span aria-hidden="true">↗</span></a>
    </p>
  </section>;
}

export default function TrafficAdmin() {
  const [days, setDays] = useState(30);
  const [admins, setAdmins] = useState(false);
  const [metric, setMetric] = useState("visitors");
  const [data, setData] = useState(null);
  const [people, setPeople] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [openId, setOpenId] = useState(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    setLoading(true);
    Promise.all([api.adminTraffic(days, admins), api.adminTrafficAccounts(days, admins)])
      .then(([s, a]) => { setData(s); setPeople(a.accounts); setError(""); })
      .catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, [days, admins, tick]);
  useEffect(() => {            // the "on the site now" count refreshes every minute
    const id = setInterval(() => setTick((t) => t + 1), 60000);
    return () => clearInterval(id);
  }, []);
  const t = data?.totals || {};
  const p = data?.previous || {};
  const devices = useMemo(() => data?.devices || [], [data]);
  return <div className={`tr${loading && data ? " tr-loading" : ""}`}>
    <div className="tr-filters">
      <div className="tr-seg" role="group" aria-label="Date range">
        {RANGES.map(([n, name]) => <button key={n} type="button" aria-pressed={days === n} onClick={() => setDays(n)}>{name}</button>)}
      </div>
      <label className="tr-check"><input type="checkbox" checked={admins} onChange={(e) => setAdmins(e.target.checked)} /> Include admin visits</label>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setTick((x) => x + 1)}>Refresh</button>
      {data && <span className="tr-live" title={`Visitors in the last 5 minutes`}><span aria-hidden="true" /> {fmt(data.live.visitors)} on the site now</span>}
    </div>
    {error && <p className="err" role="alert">{error}</p>}
    {data && !data.enabled && <p className="tr-off" role="note"><b>Counting is switched off.</b> Set TRAFFIC=on in the server's .env and restart it; visits are counted from then on.</p>}
    {!data && !error && <div className="skeleton" aria-busy="true" />}
    {data && <>
      <div className="kpis">
        <Tile icon="users" label="Visitors" value={fmt(t.visitors)}><Delta now={t.visitors} before={p.visitors} days={days} /></Tile>
        <Tile icon="file" label="Page views" value={fmt(t.views)}><Delta now={t.views} before={p.views} days={days} /></Tile>
        <Tile icon="pulse" label="Pages per visitor" value={t.views_per_visitor || "–"}><span className="kpi-sub">A visitor counts once a day</span></Tile>
        <Tile icon="key" label="Signed-in accounts" value={fmt(t.accounts)}><Delta now={t.accounts} before={p.accounts} days={days} /></Tile>
        <Tile icon="up" label="New sign-ups" value={fmt(t.signups)}><span className="kpi-sub">Accounts created in this period</span></Tile>
      </div>
      <section className="panel">
        <div className="panel-head">
          <h2>{metric === "visitors" ? "Visitors" : "Page views"} per day <span className="h-sub">since {new Date(`${data.since}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</span></h2>
          <div className="tr-seg" role="group" aria-label="Measure">
            <button type="button" aria-pressed={metric === "visitors"} onClick={() => setMetric("visitors")}>Visitors</button>
            <button type="button" aria-pressed={metric === "views"} onClick={() => setMetric("views")}>Page views</button>
          </div>
        </div>
        <DailyChart series={data.series} metric={metric} />
      </section>
      <div className="tr-grid">
        <BarList title="Top pages" sub="visitors" rows={data.pages} label={pageName} empty="No page views yet." />
        <BarList title="Where visitors come from" sub="first page of the day" rows={data.sources} empty="No visits yet." />
        <BarList title="Devices" rows={devices} />
        <BarList title="Regions" sub="from the browser's time zone" rows={data.regions} label={(tz) => (REGIONS[tz] ? `${REGIONS[tz]} (${tz})` : tz)} />
        <BarList title="Browsers" rows={data.browsers} />
        <BarList title="Operating systems" rows={data.os} />
        <BarList title="Referring sites" rows={data.referrers} empty="No visits from other sites yet." />
        <BarList title="Campaigns" sub="utm_campaign" rows={data.campaigns} empty="No links with utm_campaign yet." />
      </div>
      {data.live.pages.length > 0 && <section className="panel">
        <div className="panel-head"><h2>On the site now <span className="h-sub">last 5 minutes</span></h2></div>
        <ol className="tr-plain">{data.live.pages.map((r) => <li key={r.name || r.path}><span>{pageName(r.path)}</span><b>{fmt(r.visitors)}</b></li>)}</ol>
      </section>}
      {openId && <AccountVisits id={openId} onClose={() => setOpenId(null)} />}
      <Accounts rows={people} onOpen={setOpenId} />
    </>}
    <Analytics />
    <p className="tr-meta tr-privacy">How this is counted: each page sends one request when it opens. No cookie is set and no IP address is stored; a visitor is a code made from the browser and a salt that changes every day, so the same person on two days counts twice. Bots are not counted. Signed-in visits are kept with the account. Page views are deleted after the retention period (TRAFFIC_RETENTION_DAYS).</p>
  </div>;
}
