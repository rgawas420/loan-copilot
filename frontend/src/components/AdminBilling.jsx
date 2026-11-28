// Admin > Billing & usage: revenue and provider cost, profit and margin, where tokens go, per-user usage, the usage
// ledger, plans, model prices, payments and webhooks, invoices, the billing audit log and billing settings.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { BarChart, HBars, UsageBar, compact, dateTime, inr, periodText, shortDate, tokens } from "./Usage.jsx";
import { LANGUAGE } from "./AnswerQuality.jsx";

const SECTIONS = [["overview", "Overview"], ["profit", "Profit"], ["users", "Users"], ["ledger", "Usage ledger"],
                  ["plans", "Plans"], ["prices", "Model prices"], ["payments", "Payments"], ["invoices", "Invoices"],
                  ["audit", "Audit log"], ["terms", "Sharing terms"], ["settings", "Settings"]];
const COMPONENT_LABELS = { system: "System prompt", history: "Conversation history", context: "RAG context",
                           question: "User question", other: "Case, attachments and other input", output: "AI responses" };

function Stat({ label, value, note }) {
  return <div className="stat"><span>{label}</span><b>{value ?? "–"}</b>{note && <small className="muted">{note}</small>}</div>;
}

function useLoad(fn, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => fn().then((d) => { setData(d); setError(""); }).catch((e) => setError(e.message)), deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  return [data, error, load];
}

function Overview() {
  const [o, error] = useLoad(api.billingOverview);
  const [daily] = useLoad(api.billingDaily);
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!o) return <p className="empty">Loading…</p>;
  const comp = o.components || {};
  const b = o.ai_budget;
  return (
    <>
      {b && b.enabled && b.budget_inr > 0 && (
        <section className="panel" aria-label="Monthly AI budget">
          <h2>AI budget <span className="muted small">{b.month} (India time), all providers, resets {b.resets}</span></h2>
          <div className="stats">
            <Stat label="Spent this month" value={inr(b.spent_inr)} note={`${b.percent}% of ${inr(b.budget_inr)} · ${tokens(b.calls)} calls`} />
            <Stat label="Reserved by running requests" value={inr(b.reserved_inr)} />
            <Stat label="Left" value={inr(b.remaining_inr)} note={b.blocked ? "Budget reached: new AI requests are refused" : `Alerts at ${b.alerts.join("% and ")}%`} />
          </div>
          {b.blocked && <p className="err" role="alert">The monthly AI budget is used up: partners' AI requests are refused until {b.resets} or until the budget is raised in Settings.</p>}
          {b.alerts_sent.length > 0 && <p className="hint">Alerts sent this month: {b.alerts_sent.map((a) => `${a.threshold}%`).join(", ")}.</p>}
          {b.unpriced_models.length > 0 && <p className="hint">No price set for {b.unpriced_models.join(", ")}: their calls are counted at the
            highest price on the list. Add their prices under Model prices.</p>}
        </section>)}
      <div className="stats">
        <Stat label="Total users" value={tokens(o.total_users)} />
        <Stat label="Active subscribers" value={tokens(o.active_subscribers)}
              note={[o.trialing && `${o.trialing} on trial`, o.past_due && `${o.past_due} past due`].filter(Boolean).join(" · ")} />
        <Stat label="Free users" value={tokens(o.free_users)} />
        <Stat label="Revenue this month" value={inr(o.monthly_revenue)} note={`MRR ${inr(o.mrr)}`} />
        <Stat label="Provider AI cost (month)" value={inr(o.provider_cost_inr)} note={`$${o.provider_cost_usd} at ₹${o.usd_to_inr}/$`} />
        {o.own_keys?.calls > 0 && <Stat label="On partners' own keys (month)" value={compact(o.own_keys.total_tokens)}
          note={`${tokens(o.own_keys.calls)} calls · ${o.own_keys.users} users · billed to them`} />}
        <Stat label="Tokens this month" value={compact(o.total_tokens)} note={`${tokens(o.llm_calls)} model calls`} />
        <Stat label="Average tokens / user" value={compact(o.avg_tokens_per_user)} />
        <Stat label="Overage revenue" value={inr(o.overage_revenue)} note={`${inr(o.overage_due)} due · ${inr(o.overage_accruing)} accruing`} />
        {o.voice?.calls > 0 && <Stat label="Voice (month)" value={`${tokens(Math.round(o.voice.minutes))} min`}
          note={`${inr(o.voice.cost_inr)} · ${tokens(Math.round(o.voice.heard_s / 60))} min heard · ` +
                `${tokens(o.voice.spoken_chars)} characters spoken · ${o.voice.users} users`} />}
      </div>
      {o.estimated_calls > 0 && <p className="hint">{o.estimated_calls} call(s) this month have estimated token counts (the
        provider returned no usage, usually because an answer was stopped).</p>}
      <section className="panel">
        <h2>Tokens per day <span className="muted small">all users, last 30 days</span></h2>
        {daily && <BarChart data={daily.days.map((d) => ({ key: d.date, label: shortDate(d.date), value: d.total_tokens,
          detail: `${tokens(d.input_tokens)} in · ${tokens(d.output_tokens)} out · ${inr(d.cost * o.usd_to_inr)}` }))} />}
      </section>
      <section className="panel">
        <h2>Where the tokens go <span className="muted small">grounded answers this month</span></h2>
        <HBars rows={Object.keys(COMPONENT_LABELS).filter((k) => comp[k]).map((k) => ({ key: k, label: COMPONENT_LABELS[k], value: comp[k] }))} />
        <p className="hint">Input tokens are reported by the provider as one number; the split between system prompt,
          history, retrieved context and question is proportional to their length.</p>
      </section>
      <section className="panel">
        <h2>By model</h2>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Model</th><th className="num">Calls</th><th className="num">Input</th><th className="num">Output</th><th className="num">Total</th><th className="num">Cost</th></tr></thead>
            <tbody>{o.models.map((m) => (
              <tr key={m.provider + m.model}><td>{m.model}<small className="block muted">{m.provider}</small></td><td className="num">{tokens(m.calls)}</td>
                <td className="num">{tokens(m.input_tokens)}</td><td className="num">{tokens(m.output_tokens)}</td>
                <td className="num">{tokens(m.total_tokens)}</td><td className="num">{inr(m.cost_inr)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>
      {o.languages?.length > 0 && (
        <section className="panel">
          <h2>By answer language <span className="muted small">New Chat and Document Chat answers this month, app's keys</span></h2>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Language</th><th className="num">Answers</th><th className="num">Model calls</th><th className="num">Tokens</th>
                <th className="num">Cost</th><th className="num">Per answer</th></tr></thead>
              <tbody>{o.languages.map((l) => (
                <tr key={l.language || "none"}><td>{LANGUAGE[l.language] || l.language || <span className="muted">Not recorded</span>}</td>
                  <td className="num">{tokens(l.answers)}</td><td className="num">{tokens(l.calls)}</td>
                  <td className="num">{tokens(l.total_tokens)}</td><td className="num">{inr(l.cost_inr)}</td>
                  <td className="num">{inr(l.cost_per_answer_inr, 3)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <p className="hint">A Hindi or Marathi answer usually costs more: the question is translated to English first, and
            Devanagari text takes more tokens. "Not recorded": answers from before this report existed, or replies made
            without a language step.</p>
        </section>)}
      <section className="panel">
        <h2>Top users this month</h2>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>User</th><th className="num">Calls</th><th className="num">Tokens</th><th className="num">Provider cost</th></tr></thead>
            <tbody>{o.top_users.map((u) => (
              <tr key={u.user_id ?? "none"}><td>{u.name}<small className="block muted">{u.email}</small></td>
                <td className="num">{tokens(u.calls)}</td><td className="num">{tokens(u.total_tokens)}</td><td className="num">{inr(u.cost_inr)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>
    </>
  );
}

function UserDetail({ id, plans, mockTools, onClose, onChanged }) {
  const [d, error, load] = useLoad(() => api.billingUser(id), [id]);
  const [planId, setPlanId] = useState("");
  const [msg, setMsg] = useState("");
  async function run(fn, ok) {
    setMsg("");
    try { await fn(); await load(); onChanged(); setMsg(ok); } catch (e) { setMsg(e.message); }
  }
  if (error) return <p className="err">{error}</p>;
  if (!d) return <p className="empty">Loading…</p>;
  const u = d.usage;
  return (
    <section className="panel">
      <div className="panel-head"><h2>{d.user.name} <span className="muted small">{d.user.email}</span></h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button></div>
      <div className="stats">
        <Stat label="Plan" value={u.plan} note={[u.is_trial ? "trial" : u.status, d.team && `${d.team.role} of ${d.team.org}`].filter(Boolean).join(" · ")} />
        <Stat label="Billing period" value={periodText(u.period_start, u.period_end)} />
        {d.seat ? <>
          <Stat label="Seat AI cost this period" value={inr(d.seat.cost_inr)} note={`${u.percentage}% of ${inr(d.seat.allowance_inr)}`} />
          <Stat label="Adjustments this period" value={inr(d.seat.adjustments_inr)} />
        </> : <>
          <Stat label="Token usage" value={`${compact(u.used)} / ${compact(u.limit)}`} note={`${u.percentage}%`} />
          <Stat label="Input" value={tokens(u.input_tokens)} />
          <Stat label="Output" value={tokens(u.output_tokens)} />
        </>}
        <Stat label="Estimated provider cost" value={inr(d.provider_cost_inr)} note={`$${d.provider_cost_usd} (whole subscription)`} />
        <Stat label="Requests" value={tokens(u.requests)} />
      </div>
      <UsageBar usage={u} />
      <h3 className="sub-h">Where this user's tokens go</h3>
      <HBars rows={Object.keys(COMPONENT_LABELS).filter((k) => d.components[k]).map((k) => ({ key: k, label: COMPONENT_LABELS[k], value: d.components[k] }))} />
      {d.models.length > 0 && <HBars rows={d.models.map((m) => ({ key: `${m.model}/${m.billed_to}`,
        label: m.billed_to === "user_key" ? `${m.model} (own key)` : m.model, value: m.total_tokens,
        extra: m.billed_to === "user_key" ? "billed to the user" : inr(m.cost_inr) }))} />}
      <h3 className="sub-h">Own API keys</h3>
      {d.own_keys?.keys?.length ? (
        <>
          <p className="muted small">{d.own_keys.mode === "user_key" ? `Answers on their ${d.own_keys.active_provider} key.` : "Answers on their plan."}</p>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Provider</th><th>Key</th><th>Models</th><th>Status</th><th>Added</th><th>Last used</th></tr></thead>
              <tbody>{d.own_keys.keys.map((k) => (
                <tr key={k.provider}><td>{k.label}</td><td>••••{k.last4}</td>
                  <td className="small">{k.fast_model}<small className="block muted">{k.answer_model}</small></td>
                  <td><span className={`tag ${k.status === "ok" ? "ok" : "off"}`}>{k.status.replace("_", " ")}</span></td>
                  <td className="nowrap">{dateTime(k.created)}</td><td className="nowrap">{k.last_used ? dateTime(k.last_used) : "never"}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </>
      ) : <p className="muted small">None{d.own_keys?.session_keys ? ` saved (${d.own_keys.session_keys} for one session only)` : ""}.</p>}
      {d.seat && <SeatAdjust userId={id} onDone={(m) => { setMsg(m); load(); onChanged(); }} />}
      <h3 className="sub-h">Change plan (no payment)</h3>
      <div className="row-gap">
        <select value={planId} onChange={(e) => setPlanId(e.target.value)} aria-label="Plan">
          <option value="">Choose a plan</option>
          {plans.filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <button className="btn btn-primary btn-sm" disabled={!planId}
                onClick={() => run(() => api.billingAssignPlan(id, Number(planId)), "Plan changed. A new billing period started.")}>Assign</button>
        <span className="muted small">For complimentary plans or deals paid outside the app.</span>
      </div>
      <h3 className="sub-h">Subscriptions</h3>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Plan</th><th>Status</th><th>Period</th><th>Provider</th><th /></tr></thead>
          <tbody>{d.subscriptions.map((s) => (
            <tr key={s.id}><td>{s.plan_name}{s.is_trial ? <span className="tag">trial</span> : null}</td><td>{s.status}{s.cancel_at_period_end ? " (ends at period end)" : ""}</td>
              <td className="nowrap">{periodText(s.current_period_start, s.current_period_end)}</td>
              <td>{s.payment_provider}<small className="block muted">{s.external_subscription_id}</small></td>
              <td className="actions">{mockTools && s.payment_provider === "mock" && ["trialing", "active", "past_due"].includes(s.status) &&
                ["renew", "fail", "cancel", "expire"].map((k) => (
                  <button key={k} className="link small" onClick={() => run(() => api.billingMockEvent(s.id, k), `Test webhook sent: ${k}.`)}>{k}</button>
                ))}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {mockTools && <p className="hint">Test tools send signed webhook events through the normal webhook path (development only).</p>}
      {msg && <p className="hint" role="status">{msg}</p>}
    </section>
  );
}

function Users({ plans, mockTools }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState(null);
  const [open, setOpen] = useState(null);
  const load = useCallback(() => api.billingUsers(q.trim()).then((r) => setRows(r.users)).catch(() => setRows([])), [q]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  return (
    <>
      {open && <UserDetail id={open} plans={plans} mockTools={mockTools} onClose={() => setOpen(null)} onChanged={load} />}
      <section className="panel">
        <div className="panel-head"><h2>User usage</h2>
          <input type="search" className="search" placeholder="Search by name or email" aria-label="Search users" value={q}
                 onChange={(e) => setQ(e.target.value)} /></div>
        {rows && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>User</th><th>Plan</th><th>Billing period</th><th>Token usage</th><th className="num">Requests</th><th className="num">Cost</th></tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.user_id} className="clickable" onClick={() => setOpen(r.user_id)}>
                  <td><button className="link" onClick={() => setOpen(r.user_id)}>{r.name}</button><small className="block muted">{r.email}</small></td>
                  <td>{r.plan}{r.is_trial && <span className="tag">trial</span>}{r.status === "past_due" && <span className="tag off">past due</span>}</td>
                  <td className="nowrap">{periodText(r.period_start, r.period_end)}</td>
                  <td className="usage-cell"><span>{r.mode === "ai" ? `${r.percentage}% of ${inr(r.allowance_inr)}` : `${compact(r.used)} / ${compact(r.limit)}`}</span>
                    <UsageBar usage={{ percentage: r.percentage, blocked: r.percentage >= 100, warning: r.percentage >= 70 }} />
                    {r.org && <small className="block muted">{r.team_role} · {r.org}</small>}</td>
                  <td className="num">{tokens(r.requests)}</td><td className="num">{inr(r.cost_inr)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

const FEATURES = [["", "All types"], ["chat", "Questions"], ["recommend", "Lender match"], ["intake", "Case description"], ["system", "System"]];

function Ledger() {
  const [f, setF] = useState({ user_id: "", date_from: "", date_to: "", model: "", provider: "", conversation_id: "", subscription_id: "", feature: "" });
  const [page, setPage] = useState(0);
  const [data, setData] = useState(null);
  const [fx, setFx] = useState(88);
  const size = 50;
  const set = (k) => (e) => { setPage(0); setF((x) => ({ ...x, [k]: e.target.value })); };
  useEffect(() => { api.billingSettings().then((s) => setFx(s.settings.usd_to_inr)).catch(() => {}); }, []);
  useEffect(() => {
    const t = setTimeout(() => api.billingLedger({ ...f, limit: size, offset: page * size }).then(setData).catch(() => setData(null)), 250);
    return () => clearTimeout(t);
  }, [f, page]);
  return (
    <section className="panel">
      <h2>Usage ledger <span className="muted small">one row per model call, never changed after it is written</span></h2>
      <div className="form-grid">
        <label>User id<input inputMode="numeric" value={f.user_id} onChange={set("user_id")} /></label>
        <label>From<input type="date" value={f.date_from} onChange={set("date_from")} /></label>
        <label>To<input type="date" value={f.date_to} onChange={set("date_to")} /></label>
        <label>Model<input value={f.model} onChange={set("model")} placeholder="openai/gpt-oss-120b" /></label>
        <label>Provider<input value={f.provider} onChange={set("provider")} placeholder="groq" /></label>
        <label>Conversation<input value={f.conversation_id} onChange={set("conversation_id")} /></label>
        <label>Subscription id<input inputMode="numeric" value={f.subscription_id} onChange={set("subscription_id")} /></label>
        <label>Type<select value={f.feature} onChange={set("feature")}>{FEATURES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      </div>
      {data && (
        <>
          <p className="muted small">{tokens(data.totals.count)} calls · {tokens(data.totals.input_tokens)} input · {tokens(data.totals.output_tokens)} output ·{" "}
            <b>{tokens(data.totals.total_tokens)}</b> tokens · {inr(data.totals.cost * fx)}</p>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Date</th><th>User</th><th>Type</th><th>Model</th><th className="num">Input</th><th className="num">Output</th><th className="num">Total</th><th className="num">Cost</th></tr></thead>
              <tbody>{data.items.map((r) => (
                <tr key={r.id} title={r.system_tokens != null ? `System ${r.system_tokens} · history ${r.history_tokens} · RAG context ${r.context_tokens} · question ${r.question_tokens} · other ${r.other_tokens}` : ""}>
                  <td className="nowrap">{dateTime(r.created)}</td>
                  <td>{r.user_name || (r.user_id ? `#${r.user_id}` : <span className="muted">none</span>)}<small className="block muted">{r.plan_name}</small></td>
                  <td>{r.feature_label}<small className="block muted">{r.purpose_label}{r.request_status !== "completed" ? ` · ${r.request_status}` : ""}{r.usage_source === "estimated" ? " · estimated" : ""}{r.overage_tokens ? ` · ${tokens(r.overage_tokens)} over` : ""}</small></td>
                  <td className="muted">{r.model}</td>
                  <td className="num">{tokens(r.input_tokens)}</td><td className="num">{tokens(r.output_tokens)}</td>
                  <td className="num"><b>{tokens(r.total_tokens)}</b></td><td className="num">{inr(r.total_cost * fx, 4)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <div className="row-gap pager">
            <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Newer</button>
            <button className="btn btn-ghost btn-sm" disabled={(page + 1) * size >= data.totals.count} onClick={() => setPage((p) => p + 1)}>Older</button>
          </div>
        </>
      )}
    </section>
  );
}

const EMPTY_PLAN = { name: "", description: "", price: 0, currency: "INR", billing_interval: "monthly", token_limit: 100000,
  allowed_models: [], max_requests: 0, requests_per_minute: 20, max_concurrent: 2, max_context_tokens: 16000,
  max_output_tokens: 1200, rag_enabled: true, max_file_mb: 5, max_files_per_month: 30, allow_overage: false,
  overage_price_per_1k: 0, max_overage_tokens: 0, trial_days: 0, features: [], external_ids: {}, is_default: false,
  is_active: true, sort_order: 10, seats: 1, ai_allowance: 0, max_overage: 0, voice_minutes: 0 };
const NUM = ["price", "token_limit", "max_requests", "requests_per_minute", "max_concurrent", "max_context_tokens", "max_output_tokens",
  "max_file_mb", "max_files_per_month", "overage_price_per_1k", "max_overage_tokens", "trial_days", "sort_order", "seats",
  "ai_allowance", "max_overage", "voice_minutes"];

function PlanForm({ plan, models, onSaved, onCancel }) {
  const [p, setP] = useState({ ...EMPTY_PLAN, ...plan });
  const [err, setErr] = useState("");
  const set = (k, kind) => (e) => setP((x) => ({ ...x, [k]: kind === "bool" ? e.target.checked : e.target.value }));
  async function save(e) {
    e.preventDefault(); setErr("");
    const body = { ...p };
    for (const k of NUM) body[k] = Number(body[k]);
    body.allowed_models = typeof p.allowed_models === "string" ? p.allowed_models.split(",").map((s) => s.trim()).filter(Boolean) : p.allowed_models;
    body.features = typeof p.features === "string" ? p.features.split("\n").map((s) => s.trim()).filter(Boolean) : p.features;
    body.external_ids = { ...(p.external_ids || {}), razorpay: p.rzp ?? p.external_ids?.razorpay ?? "" };
    // a hand-entered id is used as is; an empty one lets the first checkout create the Razorpay plan
    if (p.rzp !== undefined && p.rzp !== p.external_ids?.razorpay) delete body.external_ids.razorpay_amount;
    for (const k of ["id", "code", "price_minor", "overage_price_per_1k_minor", "created", "updated", "rzp", "ai_allowance_minor",
                     "max_overage_minor", "allowance_mode", "approx_answers"]) delete body[k];
    try { await api.billingSavePlan(body, plan.id); onSaved(); } catch (x) { setErr(x.message); }
  }
  const field = (k, label, props = {}) => <label>{label}<input value={p[k]} onChange={set(k)} {...props} /></label>;
  return (
    <form className="panel inline-form" onSubmit={save}>
      <h3>{plan.id ? `Edit ${plan.name}` : "New plan"}</h3>
      <div className="form-grid">
        {field("name", "Plan name", { required: true, maxLength: 60 })}
        {field("price", "Price (₹)", { type: "number", min: 0, step: "0.01" })}
        <label>Billing interval<select value={p.billing_interval} onChange={set("billing_interval")}><option value="monthly">Monthly</option><option value="yearly">Yearly</option></select></label>
        {field("seats", "Seats (users)", { type: "number", min: 1, max: 1000 })}
        {field("ai_allowance", "AI allowance per seat (₹ of actual AI cost; 0 = use tokens)", { type: "number", min: 0, step: "0.01" })}
        {field("token_limit", "Tokens per period (when no ₹ allowance)", { type: "number", min: 0 })}
        <label>Allowed answer models (comma, basic → advanced; empty = all)
          <input value={Array.isArray(p.allowed_models) ? p.allowed_models.join(", ") : p.allowed_models} onChange={set("allowed_models")}
                 placeholder={models.join(", ")} /></label>
        {field("max_requests", "Max requests per period (0 = no limit)", { type: "number", min: 0 })}
        {field("requests_per_minute", "Requests per minute", { type: "number", min: 1 })}
        {field("max_concurrent", "Concurrent requests", { type: "number", min: 1 })}
        {field("max_context_tokens", "Max request size (tokens)", { type: "number", min: 100 })}
        {field("max_output_tokens", "Max answer length (tokens)", { type: "number", min: 50 })}
        {field("max_file_mb", "Max file size (MB)", { type: "number", min: 0 })}
        {field("max_files_per_month", "Files per period (0 = no limit)", { type: "number", min: 0 })}
        {field("trial_days", "Free trial days", { type: "number", min: 0 })}
        {field("voice_minutes", "Voice minutes per seat per period (0 = no voice)", { type: "number", min: 0, max: 100000 })}
        {field("overage_price_per_1k", "Overage price per 1,000 tokens (₹)", { type: "number", min: 0, step: "0.01" })}
        {field("max_overage_tokens", "Overage cap in tokens (0 = none)", { type: "number", min: 0 })}
        {field("max_overage", "Overage cap per seat per period, ₹ before GST (₹ allowance plans; 0 = no overage)", { type: "number", min: 0, step: "0.01" })}
        <label>Razorpay plan id<input value={p.rzp ?? p.external_ids?.razorpay ?? ""} onChange={set("rzp")} placeholder="plan_... (blank: created on first checkout)" /></label>
        {field("sort_order", "Display order", { type: "number" })}
        <label>Features (one per line)<textarea rows={4} value={Array.isArray(p.features) ? p.features.join("\n") : p.features} onChange={set("features")} /></label>
      </div>
      <div className="row-gap">
        <label className="check"><input type="checkbox" checked={p.rag_enabled} onChange={set("rag_enabled", "bool")} />Knowledge-base (RAG) answers</label>
        <label className="check"><input type="checkbox" checked={p.byok_allowed ?? true} onChange={set("byok_allowed", "bool")} />Partners may use their own API key</label>
        <label className="check"><input type="checkbox" checked={p.allow_overage} onChange={set("allow_overage", "bool")} />Allow overage (billed at period end)</label>
        <label className="check"><input type="checkbox" checked={p.is_active} onChange={set("is_active", "bool")} />Active (offered to users)</label>
        <label className="check"><input type="checkbox" checked={p.is_default} onChange={set("is_default", "bool")} />Default free plan</label>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" type="submit">Save plan</button>
        <button className="btn btn-ghost btn-sm" type="button" onClick={onCancel}>Cancel</button>
      </div>
      <p className="hint">Changes apply to everyone on the plan from their next request. Prices are before GST. With a ₹ AI
        allowance, each seat may use that much actual AI cost per period (users see a percentage, never rupees). Overage is
        never charged automatically: it needs overage enabled in Settings, this plan's cap, and the seat's own opt-in, and it
        becomes a due charge at the end of the period.</p>
    </form>
  );
}

function Plans({ plans, models, reload }) {
  const [edit, setEdit] = useState(null);
  return (
    <>
      {edit && <PlanForm plan={edit} models={models} onSaved={() => { setEdit(null); reload(); }} onCancel={() => setEdit(null)} />}
      <section className="panel">
        <div className="panel-head"><h2>Plans</h2><button className="btn btn-primary btn-sm" onClick={() => setEdit({})}>New plan</button></div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Plan</th><th className="num">Price</th><th className="num">Allowance</th><th>Limits</th><th>Overage</th><th>Status</th><th /></tr></thead>
            <tbody>{plans.map((p) => (
              <tr key={p.id} className={p.is_active ? "" : "inactive"}>
                <td><b>{p.name}</b>{p.is_default && <span className="tag">default</span>}<small className="block muted">{p.allowed_models.join(", ") || "all models"}</small></td>
                <td className="num">{inr(p.price, 0)}<small className="block muted">/{p.billing_interval === "yearly" ? "year" : "month"}</small></td>
                <td className="num">{p.ai_allowance ? <>{inr(p.ai_allowance)}<small className="block muted">per seat · {p.seats} seat{p.seats === 1 ? "" : "s"}</small></>
                  : <>{compact(p.token_limit)}<small className="block muted">tokens</small></>}</td>
                <td className="small muted">{p.requests_per_minute}/min · {p.max_concurrent} at once · answers ≤{compact(p.max_output_tokens)}
                  {p.trial_days ? ` · ${p.trial_days}-day trial` : ""}{p.rag_enabled ? "" : " · no RAG"}</td>
                <td className="small">{!p.allow_overage ? "Blocked at limit" : p.ai_allowance ? `cost × multiplier, cap ${inr(p.max_overage)}/seat` : `${inr(p.overage_price_per_1k)}/1K`}</td>
                <td><span className={`tag ${p.is_active ? "ok" : "off"}`}>{p.is_active ? "Active" : "Hidden"}</span></td>
                <td><button className="link small" onClick={() => setEdit(p)}>Edit</button></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </section>
    </>
  );
}

function Prices() {
  const [data, error, load] = useLoad(api.billingPrices);
  const [f, setF] = useState({ provider: "groq", model: "", input_per_1m: "", output_per_1m: "", cached_input_per_1m: "", per_call: "", currency: "USD" });
  const [msg, setMsg] = useState("");
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  async function save(e) {
    e.preventDefault(); setMsg("");
    try {
      await api.billingSetPrice({ ...f, input_per_1m: Number(f.input_per_1m), output_per_1m: Number(f.output_per_1m),
        cached_input_per_1m: f.cached_input_per_1m === "" ? null : Number(f.cached_input_per_1m),
        per_call: f.per_call === "" ? null : Number(f.per_call) });
      setMsg("Saved. The new price applies to calls from now on; earlier calls keep their recorded cost."); load();
    } catch (x) { setMsg(x.message); }
  }
  return (
    <section className="panel">
      <h2>Model prices <span className="muted small">provider cost per 1 million tokens</span></h2>
      {error && <p className="err">{error}</p>}
      <form className="form-grid" onSubmit={save}>
        <label>Provider<input required value={f.provider} onChange={set("provider")} /></label>
        <label>Model<input required value={f.model} onChange={set("model")} placeholder="openai/gpt-oss-120b" /></label>
        <label>Input per 1M<input required type="number" min="0" step="0.0001" value={f.input_per_1m} onChange={set("input_per_1m")} /></label>
        <label>Output per 1M<input required type="number" min="0" step="0.0001" value={f.output_per_1m} onChange={set("output_per_1m")} /></label>
        <label>Cached input per 1M (optional)<input type="number" min="0" step="0.0001" value={f.cached_input_per_1m} onChange={set("cached_input_per_1m")} /></label>
        <label>Per call (searches; optional)<input type="number" min="0" step="0.0001" value={f.per_call} onChange={set("per_call")} /></label>
        <label>Currency<input maxLength={3} value={f.currency} onChange={set("currency")} /></label>
        <label>&nbsp;<button className="btn btn-primary btn-sm" type="submit">Set price</button></label>
      </form>
      {msg && <p className="hint" role="status">{msg}</p>}
      {data && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Provider</th><th>Model</th><th className="num">Input / 1M</th><th className="num">Cached / 1M</th><th className="num">Output / 1M</th><th className="num">Per call</th><th>From</th><th>Until</th></tr></thead>
            <tbody>{data.prices.map((p) => (
              <tr key={p.id} className={p.effective_to ? "inactive" : ""}><td>{p.provider}</td><td>{p.model}</td>
                <td className="num">{p.input_per_1m} {p.currency}</td><td className="num">{p.cached_input_per_1m ?? "–"}</td>
                <td className="num">{p.output_per_1m} {p.currency}</td><td className="num">{p.per_call ?? "–"}</td>
                <td className="nowrap">{dateTime(p.effective_from)}</td><td className="nowrap">{p.effective_to ? dateTime(p.effective_to) : "current"}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <p className="hint">Check these against the provider's price list. A model without a price is recorded with zero cost.</p>
    </section>
  );
}

function Payments() {
  const [d, error, load] = useLoad(api.billingPayments);
  const [err, setErr] = useState("");
  if (error) return <p className="err">{error}</p>;
  if (!d) return <p className="empty">Loading…</p>;
  return (
    <>
      <section className="panel">
        <h2>Payments</h2>
        {d.payments.length === 0 ? <p className="empty">No payments yet.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Date</th><th>User</th><th>Payment</th><th className="num">Amount</th><th>Status</th></tr></thead>
              <tbody>{d.payments.map((p) => (
                <tr key={p.id}><td className="nowrap">{dateTime(p.created)}</td><td>{p.name}<small className="block muted">{p.email}</small></td>
                  <td>{p.provider}<small className="block muted">{p.external_payment_id}</small></td>
                  <td className="num">{inr(p.amount)}{p.refunded > 0 && <small className="block muted">−{inr(p.refunded)} refunded</small>}</td>
                  <td><span className={`tag ${p.status === "captured" ? "ok" : "off"}`}>{p.status}</span></td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </section>
      <section className="panel">
        <h2>Overage charges</h2>
        {err && <p className="err" role="alert">{err}</p>}
        {d.charges.length === 0 ? <p className="empty">No overage charges.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>User</th><th>Period</th><th>Basis</th><th className="num">Amount (before GST)</th><th>Status</th><th /></tr></thead>
              <tbody>{d.charges.map((c) => {
                const det = c.detail ? JSON.parse(c.detail) : null;
                return (
                <tr key={c.id}><td>{c.name}<small className="block muted">{c.email}</small></td><td className="nowrap">{periodText(c.period_start, c.period_end)}</td>
                  <td className="small">{det ? `${det.seats.length} seat(s) · AI cost ${inr(det.seats.reduce((a, x) => a + x.eligible_cost_inr, 0))} × ${det.multiplier}` : `${tokens(c.tokens)} tokens`}</td>
                  <td className="num">{inr(c.amount)}</td>
                  <td>{["billed", "collecting"].includes(c.status) ? <span className="tag">{c.status}</span> : (
                    <select value={c.status} aria-label="Charge status" onChange={(e) => api.billingChargeStatus(c.id, e.target.value).then(load).catch((x) => setErr(x.message))}>
                      <option value="due">Due</option><option value="paid">Paid</option><option value="waived">Waived</option></select>)}</td>
                  <td>{c.status === "due" && <button className="link small" onClick={() => api.billingCollectCharge(c.id).then(load).catch((x) => setErr(x.message))}>
                    Collect via Razorpay</button>}</td></tr>);
              })}</tbody>
            </table>
          </div>
        )}
      </section>
      <section className="panel">
        <h2>Webhook events <span className="muted small">latest 50</span></h2>
        {d.webhooks.length === 0 ? <p className="empty">No webhook events yet.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Received</th><th>Event</th><th>Status</th><th>Result</th></tr></thead>
              <tbody>{d.webhooks.map((w) => (
                <tr key={w.id}><td className="nowrap">{dateTime(w.received)}</td><td>{w.event_type}<small className="block muted">{w.provider} · {w.raw_type} · {w.event_id}</small></td>
                  <td><span className={`tag ${w.status === "processed" ? "ok" : ""}`}>{w.status}</span></td><td className="small muted">{w.detail}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <p className="hint">Each event id is processed once; repeated deliveries are ignored. Unsigned or wrongly signed webhooks are rejected.</p>
      </section>
    </>
  );
}

function SharingTerms() {
  const [d, , reload] = useLoad(api.sharingTerms);
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { if (d) setF(Object.fromEntries(Object.entries(d.terms).map(([k, v]) => [k, v ?? ""]))); }, [d]);
  if (!f) return <p className="empty">Loading…</p>;
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  async function save(e) {
    e.preventDefault(); setMsg("");
    try {
      await api.saveSharingTerms(Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === "" ? null : Number(v)])));
      setMsg("Saved."); reload();
    } catch (x) { setMsg(x.message); }
  }
  return (
    <section className="panel">
      <h2>Sharing terms <span className="muted small">used for net-revenue answers</span></h2>
      <p className="muted small">Leave a term empty when it is not agreed: answers then show the gross payout and
        say net revenue is Unverified. Nothing is assumed.</p>
      <form onSubmit={save}>
        <div className="form-grid">
          {Object.entries(d.labels).map(([k, label]) => (
            <label key={k}>{label}<input type="number" min="0" step={k === "clawback_months" ? "1" : "0.01"}
              value={f[k]} onChange={set(k)} placeholder="Not set" /></label>))}
        </div>
        <div className="row-gap"><button className="btn btn-primary btn-sm" type="submit">Save terms</button></div>
      </form>
      {msg && <p className="hint" role="status">{msg}</p>}
    </section>
  );
}

function Settings({ data, reload }) {
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { if (data) setF({ ...data.settings, warn_thresholds: data.settings.warn_thresholds.join(", "),
    llm_budget_alerts: (data.settings.llm_budget_alerts || []).join(", "),
    byok_providers: Object.fromEntries(Object.entries(data.settings.byok_providers || {}).map(([n, c]) => [n, {
      ...c, models: (c.models || []).join(", "), ...(c.hosts ? { hosts: c.hosts.join(", ") } : {}) }])) }); }, [data]);
  if (!f) return <p className="empty">Loading…</p>;
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const setProv = (n, k, bool) => (e) => setF((x) => ({ ...x, byok_providers: { ...x.byok_providers,
    [n]: { ...x.byok_providers[n], [k]: bool ? e.target.checked : e.target.value } } }));
  const listOf = (s) => String(s || "").split(",").map((v) => v.trim()).filter(Boolean);
  async function save(e) {
    e.preventDefault(); setMsg("");
    try {
      await api.billingSaveSettings({ warn_thresholds: String(f.warn_thresholds).split(",").map((x) => Number(x.trim())).filter(Boolean),
        usd_to_inr: Number(f.usd_to_inr), grace_days: Number(f.grace_days), near_limit_policy: f.near_limit_policy,
        anonymous_daily_tokens: Number(f.anonymous_daily_tokens), anonymous_max_concurrent: Number(f.anonymous_max_concurrent),
        byok_daily_requests: Number(f.byok_daily_requests), byok_vision_fallback: f.byok_vision_fallback,
        llm_budget_enabled: !!f.llm_budget_enabled, llm_budget_monthly_inr: Number(f.llm_budget_monthly_inr),
        llm_budget_alerts: String(f.llm_budget_alerts).split(",").map((x) => Number(x.trim())).filter(Boolean),
        gst_rate_pct: Number(f.gst_rate_pct), seller_legal_name: f.seller_legal_name, seller_gstin: f.seller_gstin,
        seller_address: f.seller_address, seller_state: f.seller_state, sac_code: f.sac_code, invoice_prefix: f.invoice_prefix,
        razorpay_fee_pct: Number(f.razorpay_fee_pct), fee_gst_pct: Number(f.fee_gst_pct),
        fixed_costs_monthly_inr: Number(f.fixed_costs_monthly_inr), margin_target_pct: Number(f.margin_target_pct),
        overage_enabled: !!f.overage_enabled, overage_multiplier: Number(f.overage_multiplier),
        byok_providers: Object.fromEntries(Object.entries(f.byok_providers).map(([n, c]) => [n, {
          enabled: !!c.enabled, models: listOf(c.models), ...(c.hosts !== undefined ? { hosts: listOf(c.hosts) } : {}) }])) });
      setMsg("Saved."); reload();
    } catch (x) { setMsg(x.message); }
  }
  return (
    <section className="panel">
      <h2>Billing settings</h2>
      <form onSubmit={save}>
        <div className="form-grid">
          <label>Warning thresholds (% of allowance)<input value={f.warn_thresholds} onChange={set("warn_thresholds")} placeholder="70, 90" /></label>
          <label>Request that may not fit in what is left
            <select value={f.near_limit_policy} onChange={set("near_limit_policy")}>
              <option value="block">Block it (never go over the limit)</option>
              <option value="allow">Allow it while some allowance is left</option>
            </select></label>
          <label>Grace days after a failed renewal<input type="number" min="0" value={f.grace_days} onChange={set("grace_days")} /></label>
          <label>USD to INR (for cost reports)<input type="number" min="0" step="0.01" value={f.usd_to_inr} onChange={set("usd_to_inr")} /></label>
          <label>Tokens per day without login (0 = log in required)<input type="number" min="0" value={f.anonymous_daily_tokens} onChange={set("anonymous_daily_tokens")} /></label>
          <label>Concurrent requests without login<input type="number" min="0" value={f.anonymous_max_concurrent} onChange={set("anonymous_max_concurrent")} /></label>
        </div>
        <h3 className="sub-h">Monthly AI budget</h3>
        <p className="hint">A hard limit on what the app spends on AI providers each calendar month (India time): every
          model call on the app's keys, fallback provider and background reading included. Partners' own keys do not count.
          At the limit, new AI requests are refused with a clear message.</p>
        <div className="form-grid">
          <label className="check"><input type="checkbox" checked={!!f.llm_budget_enabled}
            onChange={(e) => setF((x) => ({ ...x, llm_budget_enabled: e.target.checked }))} /> Enforce the budget</label>
          <label>Budget per month (₹)<input type="number" min="0" step="1000" value={f.llm_budget_monthly_inr} onChange={set("llm_budget_monthly_inr")} /></label>
          <label>Alerts at (% of the budget)<input value={f.llm_budget_alerts} onChange={set("llm_budget_alerts")} placeholder="70, 90" /></label>
        </div>
        <h3 className="sub-h">Profit, tax and invoices</h3>
        <p className="hint">Plan prices are before GST; GST is added on top and shown separately on invoices. The GST set-up
          (rate, SAC code, CGST/SGST or IGST) must be confirmed by your accountant.</p>
        <div className="form-grid">
          <label>Fixed costs per month (₹: hosting, backups, domain, support, tools)<input type="number" min="0" step="100" value={f.fixed_costs_monthly_inr} onChange={set("fixed_costs_monthly_inr")} /></label>
          <label>Target gross margin (%; 66.7 = profit 2 × cost)<input type="number" min="0" max="95" step="0.1" value={f.margin_target_pct} onChange={set("margin_target_pct")} /></label>
          <label>Payment provider fee (%)<input type="number" min="0" max="20" step="0.01" value={f.razorpay_fee_pct} onChange={set("razorpay_fee_pct")} /></label>
          <label>GST on that fee (%)<input type="number" min="0" max="40" step="0.01" value={f.fee_gst_pct} onChange={set("fee_gst_pct")} /></label>
          <label>GST rate on plans (%)<input type="number" min="0" max="40" step="0.01" value={f.gst_rate_pct} onChange={set("gst_rate_pct")} /></label>
          <label>Legal name<input value={f.seller_legal_name} onChange={set("seller_legal_name")} maxLength={120} /></label>
          <label>GSTIN<input value={f.seller_gstin} onChange={set("seller_gstin")} maxLength={15} placeholder="27ABCDE1234F1Z5" /></label>
          <label>State<input value={f.seller_state} onChange={set("seller_state")} maxLength={60} /></label>
          <label>SAC code<input value={f.sac_code} onChange={set("sac_code")} maxLength={10} /></label>
          <label>Invoice number prefix<input value={f.invoice_prefix} onChange={set("invoice_prefix")} maxLength={10} /></label>
          <label>Address<textarea rows={3} value={f.seller_address} onChange={set("seller_address")} maxLength={400} /></label>
        </div>
        <h3 className="sub-h">Paid usage beyond the allowance (overage)</h3>
        <p className="hint">Off until approved. When on, a seat on a ₹-allowance plan with an overage cap may opt in; it is
          then charged the actual AI cost of its extra usage × the multiplier, never above the plan's cap, as a due charge at
          the end of the period. Users see the rule before opting in.</p>
        <div className="form-grid">
          <label className="check"><input type="checkbox" checked={!!f.overage_enabled}
            onChange={(e) => setF((x) => ({ ...x, overage_enabled: e.target.checked }))} /> Offer overage</label>
          <label>Multiplier on actual AI cost<input type="number" min="1" max="20" step="0.1" value={f.overage_multiplier} onChange={set("overage_multiplier")} /></label>
        </div>
        <h3 className="sub-h">Partners' own API keys</h3>
        <p className="hint">{data.byok?.enabled
          ? "On (BYOK_ENABLED). Partners who choose their own key are answered on it and billed by their provider; their requests do not use plan tokens."
          : "Off: set BYOK_ENABLED=true (and BYOK_ENCRYPTION_KEY) in .env to offer it."}
          {data.byok?.enabled && !data.byok.encryption_configured && " BYOK_ENCRYPTION_KEY is not set: keys can be used for one session only."}</p>
        <div className="form-grid">
          <label>Own-key requests per user per day (0 = no cap)<input type="number" min="0" value={f.byok_daily_requests} onChange={set("byok_daily_requests")} /></label>
          <label>Images when the partner's provider reads none
            <select value={f.byok_vision_fallback} onChange={set("byok_vision_fallback")}>
              <option value="app">The app's vision model</option>
              <option value="ocr">OCR only</option>
            </select></label>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Provider</th><th>Offered</th><th>Allowed models (comma-separated)</th></tr></thead>
            <tbody>{Object.entries(f.byok_providers).map(([n, c]) => (
              <tr key={n}><td>{data.byok?.providers?.[n] || n}{n === "openai_compatible" && !data.byok?.openai_compatible &&
                  <small className="block muted">needs BYOK_OPENAI_COMPATIBLE=true</small>}</td>
                <td><input type="checkbox" aria-label={`Offer ${n}`} checked={!!c.enabled} onChange={setProv(n, "enabled", true)} /></td>
                <td><input value={c.models} onChange={setProv(n, "models")} aria-label={`${n} models`} />
                  {c.hosts !== undefined && <label className="small">Allowed hosts<input value={c.hosts} onChange={setProv(n, "hosts")} /></label>}</td></tr>
            ))}</tbody>
          </table>
        </div>
        <div className="row-gap">
          <button className="btn btn-primary btn-sm" type="submit">Save settings</button>
          <span className="muted small">Payment provider: <b>{data.provider}</b> (set PAYMENT_PROVIDER in .env)</span>
        </div>
      </form>
      {msg && <p className="hint" role="status">{msg}</p>}
      <h3 className="sub-h">Maintenance</h3>
      <div className="row-gap">
        <button className="btn btn-ghost btn-sm" onClick={() => api.billingRebuildTotals()
          .then((r) => setMsg(`Recomputed ${r.periods} usage periods from the ledger.`)).catch((x) => setMsg(x.message))}>
          Recompute usage counters from the ledger</button>
      </div>
    </section>
  );
}

/** Admin: add to (or take from) one seat's AI allowance for its current period, with a reason (audited). */
function SeatAdjust({ userId, onDone }) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  async function save(e) {
    e.preventDefault(); setErr("");
    try {
      await api.billingAdjustSeat(userId, Number(amount), reason.trim());
      setAmount(""); setReason("");
      onDone("Allowance adjusted for this period. The change is in the audit log.");
    } catch (x) { setErr(x.message); }
  }
  return (
    <>
      <h3 className="sub-h">Adjust this seat's allowance (this period)</h3>
      <form className="row-gap" onSubmit={save}>
        <input type="number" step="0.01" required placeholder="₹ (negative removes)" aria-label="Amount in rupees"
               value={amount} onChange={(e) => setAmount(e.target.value)} />
        <input required minLength={3} maxLength={300} placeholder="Reason (kept in the audit log)" aria-label="Reason"
               value={reason} onChange={(e) => setReason(e.target.value)} />
        <button className="btn btn-primary btn-sm" disabled={!amount || reason.trim().length < 3}>Adjust</button>
      </form>
      {err && <p className="err" role="alert">{err}</p>}
    </>
  );
}

const pct = (v) => (v == null ? "–" : `${v}%`);

/** Revenue (GST excluded), AI and fixed costs, profit and margin against the target, break-even and projection. */
function Profit({ plans }) {
  const [f, setF] = useState({ date_from: "", date_to: "", plan_id: "", org_id: "", provider: "", model: "" });
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [orgs, setOrgs] = useState([]);
  const [sim, setSim] = useState(null);
  const [seatsTotal, setSeatsTotal] = useState(50);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  useEffect(() => { api.billingOrgs().then((r) => setOrgs(r.orgs)).catch(() => {}); }, []);
  useEffect(() => {
    const t = setTimeout(() => api.billingProfit(f).then((r) => { setD(r); setErr(""); }).catch((x) => setErr(x.message)), 250);
    return () => clearTimeout(t);
  }, [f]);
  useEffect(() => { api.billingSimulate(seatsTotal).then(setSim).catch(() => setSim(null)); }, [seatsTotal]);
  return (
    <>
      <section className="panel">
        <h2>Profit <span className="muted small">GST excluded from revenue; AI cost at the rate recorded on each call</span></h2>
        <div className="form-grid">
          <label>From<input type="date" value={f.date_from} onChange={set("date_from")} /></label>
          <label>To<input type="date" value={f.date_to} onChange={set("date_to")} /></label>
          <label>Plan<select value={f.plan_id} onChange={set("plan_id")}><option value="">All plans</option>
            {plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label>Organisation<select value={f.org_id} onChange={set("org_id")}><option value="">All</option>
            {orgs.map((o) => <option key={o.id} value={o.id}>{o.name} ({o.members})</option>)}</select></label>
          <label>Provider<input value={f.provider} onChange={set("provider")} placeholder="openai" /></label>
          <label>Model<input value={f.model} onChange={set("model")} placeholder="gpt-5-2025-08-07" /></label>
        </div>
        {err && <p className="err" role="alert">{err}</p>}
      </section>
      {d && <>
        {d.alerts.length > 0 && (
          <section className="panel" aria-label="Alerts">
            <h2>Alerts</h2>
            <ul className="alerts">{d.alerts.map((a, i) => <li key={i} className={a.level === "bad" ? "err" : ""}>{a.text}</li>)}</ul>
          </section>)}
        <div className="stats">
          <Stat label="Customers paid (incl. GST)" value={inr(d.revenue.gross_paid)} note={`GST ${inr(d.revenue.gst_collected)} · fees ${inr(d.revenue.payment_fees)}`} />
          <Stat label="Net revenue" value={inr(d.revenue.net_revenue)} note={d.revenue.refunds_ex_gst ? `after ${inr(d.revenue.refunds_ex_gst)} refunds` : `${d.range.days} days`} />
          <Stat label="AI cost" value={inr(d.costs.ai)} note={`${tokens(d.costs.ai_calls)} calls · ${d.costs.users} users`} />
          <Stat label="Fixed costs (pro-rated)" value={inr(d.costs.fixed_prorated)} note={`${inr(d.settings.fixed_costs_monthly_inr)} / month`} />
          <Stat label="Gross profit" value={inr(d.profit.gross)} note={`margin ${pct(d.profit.gross_margin_pct)} · target ${d.settings.margin_target_pct}%`} />
          <Stat label="Net profit" value={inr(d.profit.net)} note={`profit ÷ cost ${d.profit.profit_to_cost ?? "–"} · target ${d.profit.target_profit_to_cost ?? "–"}`} />
          <Stat label="MRR (before GST)" value={inr(d.subscriptions.mrr)} note={`${d.subscriptions.paying} paying · ${d.subscriptions.seats_in_use} seats`} />
          <Stat label="Subscriptions" value={`${d.subscriptions.active} active`} note={`${d.subscriptions.trialing} trial · ${d.subscriptions.past_due} overdue · ${d.subscriptions.canceled_in_range} ended in range`} />
          <Stat label="Next month (projected)" value={inr(d.projection_next_month.net_profit)} note={`net MRR ${inr(d.projection_next_month.net_mrr)} − AI ${inr(d.projection_next_month.ai_cost_run_rate)} − fixed`} />
          <Stat label="Break-even" value={d.break_even_subscriptions != null ? `${d.break_even_subscriptions} subscriptions` : "–"} note="to cover fixed costs at current usage" />
          <Stat label="Failed payments" value={tokens(d.revenue.failed_payments)} note={`${d.overage.due_count} charge(s) due · ${inr(d.overage.due_amount)}`} />
          <Stat label="Overage" value={inr(d.overage.revenue)} note={`AI cost behind it ${inr(d.overage.ai_cost)}`} />
        </div>
        <section className="panel">
          <h2>By plan <span className="muted small">paying subscriptions, AI cost of the last 30 days</span></h2>
          {d.plans.length === 0 ? <p className="empty">No paying subscriptions.</p> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Plan</th><th className="num">Subs</th><th className="num">Seats</th><th className="num">MRR</th><th className="num">Net</th>
                  <th className="num">AI cost</th><th className="num">Margin</th><th className="num">Ceiling / seat</th><th className="num">Allowance / seat</th></tr></thead>
                <tbody>{d.plans.map((p) => (
                  <tr key={p.plan_id}><td>{p.plan}</td><td className="num">{p.subscriptions}</td><td className="num">{p.seats_in_use}</td>
                    <td className="num">{inr(p.mrr)}</td><td className="num">{inr(p.net_revenue)}</td><td className="num">{inr(p.ai_cost_30d)}</td>
                    <td className="num">{pct(p.gross_margin_pct)}</td><td className="num">{inr(p.cost_ceiling_per_seat)}</td>
                    <td className="num">{inr(p.ai_allowance_per_seat)}<small className="block muted">fits {inr(p.fits_allowance_per_seat)}</small></td></tr>
                ))}</tbody>
              </table>
            </div>)}
        </section>
        {d.seats.length > 0 && (
          <section className="panel">
            <h2>Seats this period <span className="muted small">most expensive first</span></h2>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Seat</th><th>Plan</th><th className="num">AI cost</th><th className="num">Allowance</th><th className="num">Ceiling</th><th className="num">Used</th></tr></thead>
                <tbody>{d.seats.map((x) => (
                  <tr key={x.user_id}><td>{x.name}<small className="block muted">{x.email}</small></td><td>{x.plan}</td>
                    <td className="num">{inr(x.cost_inr)}</td><td className="num">{inr(x.allowance_inr)}</td><td className="num">{inr(x.ceiling_inr)}</td>
                    <td className="num">{pct(x.percent_used)}</td></tr>
                ))}</tbody>
              </table>
            </div>
          </section>)}
        <section className="panel">
          <h2>Where the AI cost goes</h2>
          <HBars rows={d.by_feature.map((x) => ({ key: x.k || "none", label: x.k || "none", value: x.cost_inr, extra: `₹ · ${tokens(x.calls)} calls` }))} />
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Provider / model</th><th className="num">Calls</th><th className="num">Cost</th></tr></thead>
              <tbody>{d.by_model.map((m) => (
                <tr key={m.provider + m.model}><td>{m.model}<small className="block muted">{m.provider}</small></td>
                  <td className="num">{tokens(m.calls)}</td><td className="num">{inr(m.cost_inr)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </section>
        <section className="panel">
          <h2>Most expensive users and requests</h2>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>User</th><th className="num">Requests</th><th className="num">AI cost</th></tr></thead>
              <tbody>{d.top_users.map((u) => (
                <tr key={u.user_id ?? "none"}><td>{u.name || (u.user_id ? `#${u.user_id}` : "System / background")}<small className="block muted">{u.email}</small></td>
                  <td className="num">{tokens(u.requests)}</td><td className="num">{inr(u.cost_inr)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Request</th><th>Type</th><th className="num">Calls</th><th className="num">AI cost</th></tr></thead>
              <tbody>{d.top_requests.map((r) => (
                <tr key={r.request_id}><td className="nowrap">{dateTime(r.created)}<small className="block muted">user #{r.user_id}</small></td>
                  <td>{r.feature}</td><td className="num">{tokens(r.calls)}</td><td className="num">{inr(r.cost_inr)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </section>
      </>}
      <section className="panel">
        <div className="panel-head"><h2>30-day simulation <span className="muted small">each paid plan, allowance that fits the target</span></h2>
          <label className="small">Paying seats in total <input type="number" min="1" value={seatsTotal} style={{ width: 90 }}
            onChange={(e) => setSeatsTotal(Math.max(1, Number(e.target.value) || 1))} /></label></div>
        {sim && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Plan</th><th>Usage</th><th className="num">Customer pays</th><th className="num">GST</th><th className="num">Fee</th>
                <th className="num">Net revenue</th><th className="num">AI / seat</th><th className="num">Total cost</th><th className="num">Profit</th><th className="num">Margin</th><th>Target</th></tr></thead>
              <tbody>{sim.rows.map((r) => (
                <tr key={r.plan + r.usage}><td>{r.plan}<small className="block muted">{r.seats} seat{r.seats === 1 ? "" : "s"}</small></td><td>{r.usage}</td>
                  <td className="num">{inr(r.customer_pays)}</td><td className="num">{inr(r.gst)}</td><td className="num">{inr(r.payment_fee)}</td>
                  <td className="num">{inr(r.net_revenue)}</td><td className="num">{inr(r.ai_cost_per_seat)}</td><td className="num">{inr(r.total_cost)}</td>
                  <td className="num">{inr(r.profit)}</td><td className="num">{pct(r.margin_pct)}</td>
                  <td><span className={`tag ${r.meets_target ? "ok" : "off"}`}>{r.meets_target ? "meets" : "below"}</span></td></tr>
              ))}</tbody>
            </table>
          </div>)}
        <p className="hint">Fixed costs are shared over the paying seats you enter. "Full" is every seat using its whole
          allowance: the hard limit means a seat can never cost more than this.</p>
      </section>
    </>
  );
}

function InvoicesAdmin() {
  const [d, error] = useLoad(api.billingInvoices);
  if (error) return <p className="err">{error}</p>;
  if (!d) return <p className="empty">Loading…</p>;
  return (
    <section className="panel">
      <h2>Invoices and credit notes</h2>
      {d.invoices.length === 0 ? <p className="empty">No invoices yet. One is issued for each captured payment.</p> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Number</th><th>Date</th><th>Customer</th><th className="num">Taxable</th><th className="num">GST</th><th className="num">Total</th><th /></tr></thead>
            <tbody>{d.invoices.map((i) => (
              <tr key={i.id}><td>{i.number}<small className="block muted">{i.kind_label}</small></td><td className="nowrap">{dateTime(i.issued)}</td>
                <td>{i.buyer.name}<small className="block muted">{i.buyer.email}</small></td>
                <td className="num">{inr(i.taxable)}</td><td className="num">{inr(i.gst)}<small className="block muted">{i.gst_rate}%</small></td>
                <td className="num"><b>{inr(i.total)}</b></td><td><a className="link small" href={api.billingInvoicePdfUrl(i.id)}>PDF</a></td></tr>
            ))}</tbody>
          </table>
        </div>)}
      <p className="hint">Numbers run in sequence per financial year (April–March). The tax treatment must be confirmed by your accountant.</p>
    </section>
  );
}

function Audit() {
  const [d, error] = useLoad(api.billingAudit);
  if (error) return <p className="err">{error}</p>;
  if (!d) return <p className="empty">Loading…</p>;
  const show = (v) => (v == null ? "–" : JSON.stringify(v));
  return (
    <section className="panel">
      <h2>Billing audit log <span className="muted small">plan, seat, price and setting changes, adjustments, refunds, charges</span></h2>
      {d.entries.length === 0 ? <p className="empty">Nothing recorded yet.</p> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Before</th><th>After</th><th>Reason</th></tr></thead>
            <tbody>{d.entries.map((a) => (
              <tr key={a.id}><td className="nowrap">{dateTime(a.ts)}</td><td>{a.actor_email || (a.actor_user_id ? `#${a.actor_user_id}` : "system")}</td>
                <td>{a.action}<small className="block muted">{a.target}</small></td>
                <td className="small muted mono">{show(a.before)}</td><td className="small mono">{show(a.after)}</td><td className="small">{a.reason}</td></tr>
            ))}</tbody>
          </table>
        </div>)}
    </section>
  );
}

export default function AdminBilling() {
  const [section, setSection] = useState("overview");
  const [plans, , reloadPlans] = useLoad(api.billingPlans);
  const [settings, , reloadSettings] = useLoad(api.billingSettings);
  const mockTools = !!settings?.mock_tools;
  return (
    <>
      <nav className="seg small-seg" aria-label="Billing sections">
        {SECTIONS.map(([id, label]) => <button key={id} className={section === id ? "on" : ""} onClick={() => setSection(id)}>{label}</button>)}
      </nav>
      {section === "overview" && <Overview />}
      {section === "profit" && <Profit plans={plans?.plans || []} />}
      {section === "invoices" && <InvoicesAdmin />}
      {section === "audit" && <Audit />}
      {section === "users" && <Users plans={plans?.plans || []} mockTools={mockTools} />}
      {section === "ledger" && <Ledger />}
      {section === "plans" && plans && <Plans plans={plans.plans} models={settings?.models || []} reload={reloadPlans} />}
      {section === "prices" && <Prices />}
      {section === "payments" && <Payments />}
      {section === "terms" && <SharingTerms />}
      {section === "settings" && settings && <Settings data={settings} reload={reloadSettings} />}
    </>
  );
}
