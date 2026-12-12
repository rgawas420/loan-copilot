import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

// Admin console: Tools settings (PARTNER_TOOLS_PROMPT.md Stage 6): each tool's switch, the FOIR calculator's default
// limit and which account types see each tool, over the .env values. Backend: app/api/tools_admin.py,
// app/services/tool_settings.py. The admin console is in English (MULTILINGUAL_AUDIT.md decision 4).

const SWITCHES = [
  ["tools_page", "Tools page", "The Tools menu itself. Off hides every tool."],
  ["tool_calculators", "EMI / FOIR / LTV / DSCR calculators", "Code only, free, no AI call."],
  ["tool_knowledge", "9paisa Knowledge Series", "Admin: admins write and approve lessons; readers see nothing yet."],
  ["tool_company_category", "Company Category Check (PL)", "Admin: admins import lenders' company lists and try it."],
  ["tool_pincode", "Bank-wise PIN Code List (PL)", "Admin: admins import lenders' PIN lists and try it."],
  ["tool_cibil", "CIBIL Check (paid)", "Needs a bureau partner and the encryption key; the test bureau is refused in production."],
];
const TOOL_NAMES = {
  tools_calculators: "Calculators", tools_knowledge: "Knowledge Series", tools_company: "Company Category Check",
  tools_pincode: "PIN Code List", tools_cibil: "CIBIL Check",
};
const LENDER_DATA = ["tools_company", "tools_pincode"];
const TYPES = [["partner", "Channel Partners"], ["customer", "General Users"], ["banker", "Banking Partners"]];
const MODE_TEXT = { off: "Off", admin: "Admins only", on: "On" };

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const rs = (x) => `₹${Number(x || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const STATUS = { consent: "Waiting for consent", otp_sent: "OTP sent", payment: "Waiting for payment", paid: "Paid",
                 pulling: "Pulling", done: "Report ready", no_hit: "No record", failed: "Bureau failed" };

// CIBIL Check pulls (app/api/cibil.py admin routes): masked, never the report; payments, refunds and failures.
function CibilPulls() {
  const [data, setData] = useState(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.adminCibilList().then(setData).catch((e) => setMsg(e.status === 404 ? "" : e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!data) return msg ? <p className="err" role="alert">{msg}</p> : null;
  async function refund(id) {
    setMsg("");
    try { const v = await api.adminCibilRefund(id); setMsg(`Refund: ${v.refund_status || "requested"}.`); load(); }
    catch (e) { setMsg(e.message); }
  }
  return (
    <section className="panel">
      <h2>CIBIL Check pulls</h2>
      <p className="hint">Bureau: <b>{data.provider}</b>{data.provider === "mock" ? " (test bureau, refused in production)" : ""} ·
        price {rs(data.price.base_minor / 100)} + GST {data.price.gst_rate}% = {rs(data.price.total_minor / 100)}
        {!data.can_store && <b className="err"> · no encryption key on this server: checks cannot start</b>}.
        Names, PANs and mobiles are masked; reports are not opened from here.</p>
      {data.months.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Month</th><th className="num">Started</th><th className="num">Reports</th><th className="num">No record</th>
              <th className="num">Failed</th><th className="num">Refunded</th><th className="num">Refund failed</th>
              <th className="num">Paid</th><th className="num">Refunds</th><th className="num">Revenue (before GST)</th></tr></thead>
            <tbody>
              {data.months.map((m) => (
                <tr key={m.month}><td>{m.month}</td><td className="num">{m.started}</td><td className="num">{m.done}</td>
                  <td className="num">{m.no_hit}</td><td className="num">{m.failed}</td><td className="num">{m.refunded}</td>
                  <td className="num">{m.refund_failed}</td><td className="num">{rs(m.paid)}</td><td className="num">{rs(m.refunded)}</td>
                  <td className="num">{rs(m.revenue)}</td></tr>))}
            </tbody>
          </table>
        </div>)}
      {data.pulls.length === 0 ? <p className="empty">No CIBIL checks yet.</p> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Started</th><th>Customer</th><th>By</th><th>Status</th><th>Band</th><th>Refund</th><th /></tr></thead>
            <tbody>
              {data.pulls.map((p) => (
                <tr key={p.id}>
                  <td>{(p.created || "").slice(0, 16).replace("T", " ")}</td>
                  <td>{p.name_mask} · {p.pan_mask} · {p.mobile_mask}{p.for_self ? " (self)" : ""}</td>
                  <td>{p.by}</td>
                  <td>{STATUS[p.status] || p.status}{p.purged_at ? " · deleted" : ""}{p.error ? <small className="muted"> · {p.error}</small> : null}</td>
                  <td>{p.score_band || "–"}</td>
                  <td>{p.refund_status || "–"}</td>
                  <td>{["no_hit", "failed"].includes(p.status) && p.refund_status !== "refunded" &&
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => refund(p.id)}>Retry refund</button>}</td>
                </tr>))}
            </tbody>
          </table>
        </div>)}
      <p className="hint" role="status">{msg}</p>
    </section>
  );
}

export default function ToolsAdmin() {
  return (
    <>
      <ToolsSettings />
      <CibilPulls />
    </>
  );
}

function ToolsSettings() {
  const [data, setData] = useState(null);
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  const apply = (d) => { setData(d); setF({ ...d.settings, foir: d.settings.tool_foir_default * 100, access: d.access }); };
  const load = useCallback(() => api.toolsAdminSettings().then(apply).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!f) return <section className="panel"><h2>Tools</h2>{msg && <p className="err" role="alert">{msg}</p>}</section>;

  const changedSwitches = SWITCHES.map(([k]) => k).filter((k) => f[k] !== data.settings[k]);
  const foirChanged = Number(f.foir) !== Number((data.settings.tool_foir_default * 100).toFixed(4));
  const changedAccess = Object.keys(f.access).filter((k) => !same(f.access[k], data.access[k]));
  const dirty = changedSwitches.length > 0 || foirChanged || changedAccess.length > 0;

  function toggle(feature, kind) {
    const now = new Set(f.access[feature]);
    if (now.has(kind)) now.delete(kind); else now.add(kind);
    setF({ ...f, access: { ...f.access, [feature]: TYPES.map(([t]) => t).filter((t) => now.has(t)) } });
  }
  async function save(e) {
    e.preventDefault();
    setMsg("");
    const values = Object.fromEntries(changedSwitches.map((k) => [k, f[k]]));
    if (foirChanged) values.tool_foir_default = Number(f.foir);
    if (changedAccess.length) {
      values.access = Object.fromEntries(changedAccess.map((k) => [k, same(f.access[k], data.access_defaults[k]) ? null : f.access[k]]));
    }
    try { apply(await api.toolsAdminSave(values)); setMsg("Saved. Every server process uses these within 5 seconds; partners see the change when they next open Tools or reload."); }
    catch (err) { setMsg(err.message); }
  }
  async function reset() {
    if (!window.confirm("Forget every Tools setting saved here and use the server's .env values and the built-in access rules again?")) return;
    setMsg("");
    try { apply(await api.toolsAdminReset()); setMsg("Back to the .env values."); }
    catch (err) { setMsg(err.message); }
  }
  const saved = (k) => data.saved.includes(k);

  return (
    <form className="panel" onSubmit={save}>
      <h2>Tools</h2>
      <p className="hint">Defaults come from the server's .env (TOOLS_PAGE, TOOL_*). A value saved here replaces it for every
        server process within 5 seconds; <b>Reset to defaults</b> goes back to .env. Release steps and data formats: TOOLS.md.</p>

      <h3>Switches</h3>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Tool</th><th>Now</th><th>.env</th><th>What it means</th></tr></thead>
          <tbody>
            {SWITCHES.map(([k, label, note]) => (
              <tr key={k}>
                <td><b>{label}</b>{saved(k) && <small className="muted"> · saved here</small>}</td>
                <td>
                  <select aria-label={label} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}>
                    {data.choices[k].map((c) => <option key={c} value={c}>{MODE_TEXT[c]}</option>)}
                  </select>
                </td>
                <td className="muted">{MODE_TEXT[data.defaults[k]] || data.defaults[k]}</td>
                <td><small className="muted">{note}</small></td>
              </tr>))}
          </tbody>
        </table>
      </div>
      {f.tools_page === "off" && <p className="hint">The Tools page is off: no tool shows, whatever its own switch says.</p>}

      <h3>FOIR calculator</h3>
      <div className="form-grid">
        <label>Default FOIR limit (%) when the partner leaves it blank
          <input type="number" required min={data.foir_range[0]} max={data.foir_range[1]} step="0.5" value={f.foir}
                 onChange={(e) => setF({ ...f, foir: e.target.value })} />
          <small className="muted">.env {data.defaults.tool_foir_default * 100}% · {data.foir_range[0]}–{data.foir_range[1]}%
            {saved("tool_foir_default") ? " · saved here" : ""}. Shown as a market figure, never as a lender's rule.</small>
        </label>
      </div>

      <h3>Who sees each tool</h3>
      {!data.account_types_on && <p className="hint">Account types are off (ACCOUNT_TYPES): every account is treated as a partner, so only the Partners column applies now.</p>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Tool</th>{TYPES.map(([t, l]) => <th key={t}>{l}</th>)}<th>Built-in rule</th></tr></thead>
          <tbody>
            {Object.keys(TOOL_NAMES).map((feature) => (
              <tr key={feature}>
                <td><b>{TOOL_NAMES[feature]}</b>{data.access_saved.includes(feature) && <small className="muted"> · saved here</small>}</td>
                {TYPES.map(([t, l]) => (
                  <td key={t}><input type="checkbox" aria-label={`${TOOL_NAMES[feature]}: ${l}`} checked={f.access[feature].includes(t)}
                                     onChange={() => toggle(feature, t)} /></td>))}
                <td className="muted">{data.access_defaults[feature].map((t) => (t === "partner" ? "Partners" : "Users")).join(" + ")}</td>
              </tr>))}
          </tbody>
        </table>
      </div>
      {LENDER_DATA.some((k) => f.access[k].includes("customer")) && (
        <p className="err" role="alert">Lenders' company and PIN lists are usually confidential partner material. Give them to customers only if the lenders allow it.</p>)}
      {Object.keys(TOOL_NAMES).some((k) => f.access[k].length === 0) && (
        <p className="hint">A tool with no account type ticked is seen by admins and support managers only.</p>)}

      <div className="row-gap">
        <button className="btn btn-primary btn-sm" type="submit" disabled={!dirty}>Save settings</button>
        <button className="btn btn-ghost btn-sm" type="button" disabled={!dirty} onClick={() => { apply(data); setMsg(""); }}>Undo changes</button>
        <button className="btn btn-ghost btn-sm" type="button" onClick={reset}>Reset to defaults</button>
      </div>
      <p className="hint" role="status">{msg}</p>
    </form>
  );
}
