// Settings > Usage & billing: current plan, usage, usage by day and model, plans (upgrade, trial, downgrade,
// cancel), team seats, usage history, invoices and payments. A paid plan is switched on by the server only after it
// has verified the payment with the provider; this page only starts the checkout.
// AI-allowance plans (usage.mode === "ai"): the server sends percentages and approximate answers only, never rupee
// costs, tokens or model names, and this page shows exactly that.
import { checkoutColor } from "../skin.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { loadScript } from "../loadScript.js";
import Icon from "./Icon.jsx";
import { BarChart, HBars, OwnKeyUsage, PROVIDER_LABELS, UsageBar, compact, dateTime, inr, longDate, periodText, shortDate,
         tokens } from "./Usage.jsx";

const RANGES = [{ id: "7d", label: "7 days" }, { id: "30d", label: "30 days" }, { id: "period", label: "Current billing period" }];
const STATUS = { active: "Active", trialing: "Trial", past_due: "Payment overdue", canceled: "Canceled", expired: "Expired" };
const per = (p) => (p.billing_interval === "yearly" ? "year" : "month");

function MockCheckout({ checkout, onDone, onClose }) {
  const ref = useRef(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { const d = ref.current; d?.showModal(); return () => d?.close(); }, []);
  async function finish(outcome) {
    setBusy(true); setErr("");
    try { await api.mockComplete(checkout.checkout_id, outcome); onDone(outcome); }
    catch (e) { setErr(e.message); setBusy(false); }
  }
  return (
    <dialog ref={ref} className="dialog" onClose={onClose} onCancel={onClose} aria-labelledby="mock-title">
      <div className="dialog-body">
        <h2 id="mock-title">Test checkout</h2>
        <p className="hint">Test mode: no real money moves. The server receives signed test webhooks, exactly as it
          would from the payment provider.</p>
        <p><b>{checkout.plan}</b> plan · {inr(checkout.amount)}</p>
        {err && <p className="err" role="alert">{err}</p>}
        <div className="row-gap">
          <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => finish("success")}>Pay {inr(checkout.amount)}</button>
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => finish("fail")}>Simulate a failed payment</button>
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={onClose}>Cancel</button>
        </div>
      </div>
    </dialog>
  );
}

function PlanCard({ plan, sub, trialAvailable, busy, onSubscribe, onTrial, onDowngrade }) {
  const current = sub.plan.id === plan.id;
  const curPrice = sub.is_trial ? 0 : sub.plan.price;
  let action = null;
  if (current && !sub.is_trial) action = <span className="tag ok">Current plan</span>;
  else if (plan.price > curPrice || (current && sub.is_trial)) {
    action = (
      <div className="plan-actions">
        <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => onSubscribe(plan)}>
          {current ? "Subscribe now" : "Upgrade"}</button>
        {plan.trial_days > 0 && trialAvailable && sub.is_free && (
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => onTrial(plan)}>
            Start {plan.trial_days}-day free trial</button>
        )}
      </div>
    );
  } else if (sub.pending_plan?.id === plan.id) action = <span className="tag">Starts at renewal</span>;
  else action = <button className="btn btn-ghost btn-sm" disabled={busy || sub.is_free} onClick={() => onDowngrade(plan)}>Downgrade</button>;
  return (
    <div className={`plan-card${current ? " current" : ""}`}>
      <h3>{plan.name}</h3>
      <p className="plan-price">{plan.price ? inr(plan.price, 0) : "₹0"}<span> / {per(plan)}</span></p>
      {plan.allowance_mode === "ai"
        ? <p className="plan-tokens"><b>{plan.seats} seat{plan.seats === 1 ? "" : "s"}</b>
            {plan.approx_answers != null && <> · about <b>{tokens(plan.approx_answers)}</b> answers per seat / {per(plan)}</>}</p>
        : <p className="plan-tokens"><b>{tokens(plan.token_limit)}</b> tokens / {per(plan)}</p>}
      <ul>{plan.features.map((f) => <li key={f}><Icon name="check" size={14} />{f}</li>)}</ul>
      {action}
    </div>
  );
}

function History({ ai }) {
  const [page, setPage] = useState(0);
  const [data, setData] = useState(null);
  const size = 20;
  useEffect(() => { api.usageHistory(page * size, size).then(setData).catch(() => setData({ items: [], totals: {} })); }, [page]);
  if (!data) return <p className="empty">Loading…</p>;
  if (!data.items.length && page === 0) return <p className="empty">No AI usage yet.</p>;
  return (
    <>
      <div className="table-wrap">
        <table className="table">
          {ai ? <thead><tr><th>Date</th><th>Type</th><th>Status</th></tr></thead>
            : <thead><tr><th>Date</th><th>Type</th><th>Model</th><th className="num">Input</th><th className="num">Output</th><th className="num">Total</th></tr></thead>}
          <tbody>
            {ai && data.items.map((r) => (
              <tr key={r.id}>
                <td className="nowrap">{dateTime(r.created)}</td>
                <td>{r.feature_label}<small className="block muted">{r.purpose_label}</small></td>
                <td className="muted">{r.billed_to === "user_key" ? "Your own key" : r.request_status}</td>
              </tr>
            ))}
            {!ai && data.items.map((r) => (
              <tr key={r.id}>
                <td className="nowrap">{dateTime(r.created)}</td>
                <td>{r.feature_label}<small className="block muted">{r.purpose_label}{r.request_status !== "completed" ? ` · ${r.request_status}` : ""}
                  {r.usage_source === "estimated" ? " · estimated" : ""}</small></td>
                <td className="muted">{r.model}{r.billed_to === "user_key" &&
                  <small className="block">Your {PROVIDER_LABELS[r.provider] || r.provider} key</small>}</td>
                <td className="num">{tokens(r.input_tokens)}</td>
                <td className="num">{tokens(r.output_tokens)}</td>
                <td className="num"><b>{tokens(r.total_tokens)}</b></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row-gap pager">
        <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Newer</button>
        <span className="muted small">{page * size + 1}–{page * size + data.items.length} of {tokens(data.totals.count)}</span>
        <button className="btn btn-ghost btn-sm" disabled={(page + 1) * size >= data.totals.count} onClick={() => setPage((p) => p + 1)}>Older</button>
      </div>
    </>
  );
}

/** An AI-allowance seat: % used and left, approximate answers left, and the overage rule (opt-in) when offered. */
function SeatUsage({ usage, busy, onOptIn }) {
  const offer = usage.overage_offer;
  return (
    <section className="panel">
      <h2>Your AI allowance <span className="muted small">this billing period</span></h2>
      <div className="stats">
        <div className="stat"><span>Used</span><b>{Math.round(usage.percentage)}%</b></div>
        <div className="stat"><span>Remaining</span><b>{Math.round(usage.remaining_percent)}%</b></div>
        <div className="stat"><span>Answers left</span><b>{usage.answers_left != null ? `about ${tokens(usage.answers_left)}` : "–"}</b></div>
        <div className="stat"><span>AI requests</span><b>{tokens(usage.requests)}{usage.max_requests ? <small className="muted"> / {tokens(usage.max_requests)}</small> : null}</b></div>
      </div>
      <p className="hint">Answers left is approximate: it is based on what your recent answers used. Long documents and
        detailed analyses use more of the allowance than short questions.</p>
      {offer && (
        <div className="overage-box">
          <p><b>Paid usage beyond your allowance</b> is {offer.opted_in ? "on" : "off"} for your seat.
            It is charged at {offer.multiplier}× the actual AI cost of the extra usage, at most {inr(offer.cap, 0)} + GST per
            billing period, and added to the team's next invoice. Nothing is charged unless you turn it on.</p>
          {offer.opted_in && usage.overage_amount > 0 && <p className="small">So far this period: {inr(usage.overage_amount)} + GST.</p>}
          <button className={`btn btn-sm ${offer.opted_in ? "btn-ghost" : "btn-primary"}`} disabled={busy}
                  onClick={() => onOptIn(!offer.opted_in)}>{offer.opted_in ? "Turn off" : "Turn on paid usage"}</button>
        </div>
      )}
    </section>
  );
}

/** The team's seats: members and roles; the owner and admins add / remove members and see each seat's % used. */
function TeamPanel({ onChanged }) {
  const [team, setTeam] = useState(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.team().then(setTeam).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);
  async function act(fn) {
    setBusy(true); setErr("");
    try { setTeam(await fn()); onChanged?.(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  if (!team || (team.seats <= 1 && team.members.length <= 1)) return null;     // a one-seat plan: no team to manage
  const waiting = team.waiting || [];                 // seat requests for partners awaiting 9paisa approval (D6)
  const full = team.used_seats + (team.reserved_seats || 0) >= team.seats;
  return (
    <section className="panel">
      <h2>Team <span className="muted small">{team.used_seats} of {team.seats} seats used{waiting.length ? ` (${waiting.length} kept for approval)` : ""} · {team.plan}</span></h2>
      {err && <p className="err" role="alert">{err}</p>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Member</th><th>Role</th>{team.can_manage && <th className="num">Allowance used</th>}<th /></tr></thead>
          <tbody>
            {team.members.map((m) => (
              <tr key={m.user_id}>
                <td>{m.name}{m.you && <span className="tag">You</span>}<small className="block muted">{m.email}</small>
                  {!m.seat_covered && <small className="block err">No seat on the current plan</small>}</td>
                <td>{team.role === "owner" && m.role !== "owner" ? (
                  <select value={m.role} disabled={busy} onChange={(e) => act(() => api.teamRole(m.user_id, e.target.value))}>
                    <option value="member">Member</option><option value="admin">Admin</option>
                  </select>) : <span className="cap">{m.role}</span>}</td>
                {team.can_manage && <td className="num">{m.percentage != null ? `${Math.round(m.percentage)}%` : "–"}</td>}
                <td className="num">{m.role !== "owner" && (team.can_manage || m.you) && (
                  <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => act(() => api.teamRemove(m.user_id))}>
                    {m.you ? "Leave" : "Remove"}</button>)}</td>
              </tr>
            ))}
            {waiting.map((m) => (
              <tr key={`w${m.user_id}`}>
                <td>{m.name}<small className="block muted">{m.email}</small>
                  <span className="tag warn">Waiting for 9paisa approval</span></td>
                <td><span className="cap">{m.role}</span></td>
                {team.can_manage && <td className="num">–</td>}
                <td className="num"><button className="btn btn-ghost btn-sm" disabled={busy}
                  onClick={() => act(() => api.teamCancelRequest(m.user_id))}>Cancel</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {team.can_manage && (full
        ? <p className="hint">All seats are in use. Upgrade the plan or remove a member to add someone.</p>
        : (
          <form className="row-gap team-add" onSubmit={(e) => { e.preventDefault(); act(() => api.teamAdd(email.trim(), role)).then(() => setEmail("")); }}>
            <label className="sr-only" htmlFor="team-email">Email of the member to add</label>
            <input id="team-email" type="email" required placeholder="Email of an existing account" value={email}
                   onChange={(e) => setEmail(e.target.value)} />
            {team.role === "owner" && (
              <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">
                <option value="member">Member</option><option value="admin">Admin</option>
              </select>)}
            <button className="btn btn-primary btn-sm" disabled={busy || !email.trim()}>Add member</button>
          </form>))}
      {waiting.length > 0 && <p className="hint">A new Channel Partner joins once the 9paisa team approves their account.
        Their seat is kept for them until then.</p>}
      <p className="hint">Each member has their own monthly AI allowance; unused allowance is not shared or carried over.
        Members see only their own usage.</p>
    </section>
  );
}

/** Tax invoices and credit notes (owner and admins of the team). */
function Invoices() {
  const [list, setList] = useState(null);
  useEffect(() => { api.invoices().then((r) => setList(r.invoices)).catch(() => setList([])); }, []);
  if (!list?.length) return null;
  return (
    <>
      <h3 className="sub-h">Invoices</h3>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Number</th><th>Date</th><th className="num">Taxable</th><th className="num">GST</th><th className="num">Total</th><th /></tr></thead>
          <tbody>
            {list.map((i) => (
              <tr key={i.id}>
                <td>{i.number}<small className="block muted">{i.kind_label}</small></td>
                <td className="nowrap">{longDate(i.issued)}</td>
                <td className="num">{inr(i.taxable)}</td>
                <td className="num">{inr(i.gst)}<small className="block muted">{i.gst_rate}%</small></td>
                <td className="num"><b>{inr(i.total)}</b></td>
                <td className="num"><a className="link small" href={api.invoicePdfUrl(i.id)}>PDF</a></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function BillingPage({ sidebarOpen, onOpenSidebar, onUsageChanged }) {
  const [usage, setUsage] = useState(null);
  const [subData, setSubData] = useState(null);
  const [plans, setPlans] = useState([]);
  const [range, setRange] = useState("7d");
  const [daily, setDaily] = useState(null);
  const [models, setModels] = useState(null);
  const [categories, setCategories] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState({ text: "", error: false });
  const [mock, setMock] = useState(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const plansRef = useRef(null);

  const load = useCallback(async () => {
    try {
      const [u, s, p, m] = await Promise.all([api.usage(), api.subscription(), api.plans(), api.usageByModel("period")]);
      setUsage(u); setSubData(s); setPlans(p.plans); setModels(m.models); setCategories(m.categories || null);
      onUsageChanged?.(u);
    } catch (e) { setMsg({ text: e.message, error: true }); }
  }, [onUsageChanged]);
  useEffect(() => { load(); }, [load]);
  const msgRef = useRef(null);
  // the message sits at the top; bring it into view when it appears (e.g. a failed checkout lower down the page)
  useEffect(() => { if (msg.text) msgRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }); }, [msg]);
  useEffect(() => { api.usageDaily(range).then((d) => setDaily(d.days)).catch(() => setDaily([])); }, [range]);

  async function run(fn, ok) {
    setBusy(true); setMsg({ text: "", error: false });
    try { await fn(); await load(); if (ok) setMsg({ text: ok, error: false }); }
    catch (e) { setMsg({ text: e.message, error: true }); }
    finally { setBusy(false); }
  }

  async function subscribe(plan) {
    setBusy(true); setMsg({ text: "", error: false });
    try {
      const { checkout } = await api.checkout(plan.id);
      if (checkout.provider === "mock") { setMock(checkout); return; }
      await loadScript("https://checkout.razorpay.com/v1/checkout.js");
      new window.Razorpay({
        key: checkout.key, subscription_id: checkout.subscription_id, name: checkout.name,
        description: checkout.description, prefill: checkout.prefill, theme: { color: checkoutColor() },
        handler: (resp) => run(() => api.verifyCheckout(checkout.checkout_id, resp),
          "Payment confirmed. Your new plan is active."),
        modal: { ondismiss: () => setBusy(false) },
      }).open();
    } catch (e) { setMsg({ text: e.message, error: true }); }
    finally { setBusy(false); }
  }

  const sub = subData?.subscription;
  const ai = usage?.mode === "ai";
  return (
    <div className="chat-main admin-main">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">Usage &amp; billing</h1>
      </header>
      <div className="admin-scroll">
        <div className="admin-wrap">
          {msg.text && <p ref={msgRef} className={msg.error ? "err" : "ok-note"} role={msg.error ? "alert" : "status"}>{msg.text}</p>}
          {!sub || !usage ? <p className="empty">Loading…</p> : (
            <>
              <section className="panel plan-now">
                <div className="plan-now-head">
                  <div>
                    <span className="muted small">Current plan</span>
                    <h2 className="plan-name">{sub.plan.name}
                      <span className={`tag ${sub.status === "past_due" ? "off" : "ok"}`}>{STATUS[sub.status] || sub.status}</span></h2>
                    <p className="muted">{sub.plan.price ? `${inr(sub.plan.price, 0)} + GST / ${per(sub.plan)}` : "Free"} ·{" "}
                      {ai ? `${sub.plan.seats} seat${sub.plan.seats === 1 ? "" : "s"}, each with its own AI allowance`
                        : `${tokens(sub.plan.token_limit)} tokens / ${per(sub.plan)}`}</p>
                  </div>
                  <div className="plan-now-dates">
                    {sub.is_trial ? <>Trial ends<b>{longDate(sub.current_period_end)}</b></>
                      : sub.cancel_at_period_end ? <>Ends<b>{longDate(sub.current_period_end)}</b></>
                      : sub.status === "past_due" ? <>Payment due since<b>{longDate(sub.current_period_end)}</b></>
                      : sub.renews ? <>Renews<b>{longDate(sub.renewal_date)}</b></>
                      : <>Usage resets<b>{longDate(sub.current_period_end)}</b></>}
                  </div>
                </div>
                <div className="plan-meter">
                  {ai ? (
                    <div className="row-between"><span><b>{Math.round(usage.percentage)}%</b> of your AI allowance used</span>
                      <span className="muted">{Math.round(usage.remaining_percent)}% left
                        {usage.answers_left != null && ` · approximately ${tokens(usage.answers_left)} answers`}</span></div>
                  ) : (
                    <div className="row-between"><span><b>{tokens(usage.used)}</b> used</span>
                      <span className="muted">{Math.round(usage.percentage)}% of {tokens(usage.limit)}</span></div>
                  )}
                  <UsageBar usage={usage} />
                  <p className="muted small">Billing period {periodText(usage.period_start, usage.period_end)}
                    {!ai && usage.in_progress > 0 && ` · ${tokens(usage.in_progress)} reserved for answers in progress`}
                    {ai && usage.in_progress_percent > 0 && ` · ${usage.in_progress_percent}% held for answers in progress`}</p>
                  {ai && usage.seat_covered === false && <p className="usage-warn inline strong"><Icon name="alert" size={16} />
                    Your team's plan has no free seat for you. Ask the team owner to upgrade or free a seat.</p>}
                </div>
                {usage.warning && <p className={`usage-warn inline ${usage.warning.level}`}><Icon name="alert" size={16} />{usage.warning.message}</p>}
                {sub.status === "past_due" && <p className="usage-warn inline strong"><Icon name="alert" size={16} />
                  Your last payment did not go through. Update your payment with the provider to keep your plan.</p>}
                {sub.cancel_at_period_end && <p className="hint">Your subscription is canceled. You keep {sub.plan.name} until
                  {" "}{longDate(sub.current_period_end)}, then move to the free plan. Your chats and history are kept.</p>}
                {sub.pending_plan && <p className="hint">You move to {sub.pending_plan.name} on {longDate(sub.current_period_end)}.</p>}
                <div className="row-gap">
                  <button className="btn btn-primary btn-cta btn-sm" onClick={() => plansRef.current?.scrollIntoView({ behavior: "smooth" })}>
                    {sub.is_free ? "Upgrade plan" : "Manage subscription"}</button>
                  {!sub.is_free && !sub.cancel_at_period_end && !sub.is_trial && (confirmCancel ? (
                    <>
                      <span className="small">Cancel at the end of this period?</span>
                      <button className="btn btn-danger btn-sm" disabled={busy}
                              onClick={() => run(api.cancelSubscription, "Subscription canceled at the end of the period.").then(() => setConfirmCancel(false))}>
                        Yes, cancel</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => setConfirmCancel(false)}>Keep it</button>
                    </>
                  ) : <button className="btn btn-ghost btn-sm" onClick={() => setConfirmCancel(true)}>Cancel subscription</button>)}
                </div>
              </section>

              {ai ? <SeatUsage usage={usage} busy={busy} onOptIn={(v) => run(() => api.overageOptIn(v),
                v ? "Paid usage beyond your allowance is on for your seat." : "Paid usage beyond your allowance is off.")} /> : (
              <section className="panel">
                <h2>Usage this billing period <span className="muted small">on your 9paisa plan</span></h2>
                <div className="stats">
                  <div className="stat"><span>Used</span><b>{tokens(usage.used)}</b></div>
                  <div className="stat"><span>Limit</span><b>{tokens(usage.limit)}</b></div>
                  <div className="stat"><span>Remaining</span><b>{tokens(usage.remaining)}</b></div>
                  <div className="stat"><span>Input tokens</span><b>{tokens(usage.input_tokens)}</b></div>
                  <div className="stat"><span>Output tokens</span><b>{tokens(usage.output_tokens)}</b></div>
                  <div className="stat"><span>AI requests</span><b>{tokens(usage.requests)}{usage.max_requests ? <small className="muted"> / {tokens(usage.max_requests)}</small> : null}</b></div>
                </div>
                {usage.allow_overage && (
                  <p className="hint">Usage over the allowance is billed at {inr(usage.overage_price_per_1k)} per 1,000 tokens at the
                    end of the period. Overage so far: {tokens(usage.overage_tokens)} tokens ({inr(usage.overage_amount)}).</p>
                )}
              </section>)}

              <TeamPanel onChanged={load} />

              <OwnKeyUsage byok={usage.byok} />

              <section className="panel">
                <div className="panel-head">
                  <h2>{ai ? "Usage by day" : "Token usage"}</h2>
                  <nav className="seg small-seg" aria-label="Range">
                    {RANGES.map((r) => <button key={r.id} className={range === r.id ? "on" : ""} onClick={() => setRange(r.id)}>{r.label}</button>)}
                  </nav>
                </div>
                {daily && (ai
                  ? <BarChart unit="% of allowance" data={daily.map((d) => ({ key: d.date, label: shortDate(d.date), value: d.percent,
                      detail: `${d.requests} request${d.requests === 1 ? "" : "s"}` }))} />
                  : <BarChart data={daily.map((d) => ({ key: d.date, label: shortDate(d.date), value: d.total_tokens,
                      detail: `${tokens(d.input_tokens)} input · ${tokens(d.output_tokens)} output` }))} />)}
              </section>

              <section className="panel">
                <h2>{ai ? "Usage by kind of work" : "Usage by model"} <span className="muted small">this billing period</span></h2>
                {ai ? (categories && <HBars rows={categories.map((x) => ({ key: x.feature, label: x.label, value: x.percent,
                  extra: `% · ${x.requests} request${x.requests === 1 ? "" : "s"}` }))} />)
                  : (models && <HBars rows={models.map((m) => ({ key: `${m.provider}/${m.model}/${m.billed_to}`,
                    label: m.billed_to === "user_key" ? `${m.model} (your key)` : m.model, value: m.total_tokens,
                    extra: `· ${m.calls} call${m.calls === 1 ? "" : "s"}` }))} />)}
              </section>

              <section className="panel" ref={plansRef}>
                <h2>Plans</h2>
                <div className="plan-grid">
                  {plans.map((p) => (
                    <PlanCard key={p.id} plan={p} sub={sub} trialAvailable={subData.trial_available} busy={busy}
                              onSubscribe={subscribe}
                              onTrial={(pl) => run(() => api.startTrial(pl.id), `Your ${pl.name} trial has started.`)}
                              onDowngrade={(pl) => run(() => api.downgrade(pl.id),
                                pl.price ? `You move to ${pl.name} at the end of this period.` : "You move to the free plan at the end of this period.")} />
                  ))}
                </div>
                <p className="hint">Upgrades start a new billing period with the new allowance as soon as the payment is confirmed.
                  Downgrades and cancellations apply at the end of the current period.</p>
              </section>

              <section className="panel">
                <h2>Usage history</h2>
                <History ai={ai} />
              </section>

              <section className="panel">
                <h2>Payments and invoices</h2>
                {subData.payments.length === 0 && subData.charges.length === 0 ? <p className="empty">No payments yet.</p> : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead><tr><th>Date</th><th>Description</th><th className="num">Amount</th><th>Status</th></tr></thead>
                      <tbody>
                        {subData.payments.map((p) => (
                          <tr key={`p${p.id}`}>
                            <td className="nowrap">{dateTime(p.created)}</td>
                            <td>Subscription payment<small className="block muted">{p.external_payment_id}</small></td>
                            <td className="num">{inr(p.amount)}{p.refunded > 0 && <small className="block muted">refunded {inr(p.refunded)}</small>}</td>
                            <td><span className={`tag ${p.status === "captured" ? "ok" : "off"}`}>{p.status.replace("_", " ")}</span></td>
                          </tr>
                        ))}
                        {subData.charges.map((ch) => (
                          <tr key={`c${ch.id}`}>
                            <td className="nowrap">{dateTime(ch.created)}</td>
                            <td>Overage, {compact(ch.tokens)} tokens<small className="block muted">{periodText(ch.period_start, ch.period_end)}</small></td>
                            <td className="num">{inr(ch.amount)}</td>
                            <td><span className={`tag ${ch.status === "paid" ? "ok" : ""}`}>{ch.status}</span></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <Invoices />
                <h3 className="sub-h">Payment method</h3>
                <p className="hint">{subData.provider === "razorpay"
                  ? "Cards, UPI and net banking are entered in Razorpay's secure checkout. This app never sees or stores your card details."
                  : "Test mode: payments are simulated and no real money moves."}</p>
              </section>
            </>
          )}
        </div>
      </div>
      {mock && <MockCheckout checkout={mock} onClose={() => setMock(null)}
                             onDone={(outcome) => { setMock(null); load(); setMsg(outcome === "success"
                               ? { text: "Payment confirmed. Your new plan is active.", error: false }
                               : { text: "The payment failed, so your plan has not changed.", error: true }); }} />}
    </div>
  );
}
