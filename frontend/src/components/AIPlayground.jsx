import { useEffect, useState } from "react";
import { api } from "../api.js";
import Markdown from "./Markdown.jsx";
import VerificationStatus from "./VerificationStatus.jsx";

// Admin > AI Intelligence > Playground: a made-up customer under the published rules and a draft, side by side. The
// preview is free (no model). With AI the spend counts against the monthly cap, so the cost is shown and accepted first.

const BLANK = { loan_type: "", employment: "", monthly_income: "", loan_amount: "", cibil: "", existing_emi: "", property_type: "",
                property_location: "" };

function Side({ title, s }) {
  if (!s) return null;
  return (
    <section className="ai-side">
      <h4>{title}</h4>
      <p className="ai-meta"><b>Response rule:</b> {s.response_rule ? `${s.response_rule.name} (v${Object.values(s.response_rule.rule_versions)[0]})` : "None"}</p>
      <p className="ai-meta"><b>Lender rule:</b> {s.lender_rule?.name ? `${s.lender_rule.name} (v${Object.values(s.lender_rule.rule_versions)[0]})` : "None"}</p>
      {s.response_rule?.resolutions?.map((r) => <p className="hint" key={r}>{r}</p>)}
      {s.rule_text && <details><summary>Text added to the prompt</summary><pre className="ai-pre">{s.rule_text}</pre></details>}
      {s.lenders.length > 0 && (
        <div className="table-wrap">
          <table className="table"><thead><tr><th>#</th><th>Lender</th><th>Band</th><th>Why</th></tr></thead>
            <tbody>{s.lenders.map((l, i) => <tr key={l.lender}><td>{i + 1}</td><td>{l.lender}</td><td>{l.band}</td><td>{l.reasons.join("; ") || l.label}</td></tr>)}</tbody>
          </table>
        </div>
      )}
      {s.order_note && <p className="hint">{s.order_note}</p>}
      {s.calculations && <details><summary>Calculations</summary><Markdown text={s.calculations} /></details>}
      {s.evidence.length > 0 && (
        <details><summary>Evidence ({s.evidence.length})</summary>
          <ul className="ai-history">{s.evidence.map((e) => <li key={e.ref}>{e.ref}: {e.title}{e.page ? `, page ${e.page}` : ""}</li>)}</ul>
        </details>
      )}
      {s.app_reply && <div className="ai-answer"><b>The app answers this itself:</b><Markdown text={s.app_reply} /></div>}
      {s.not_found && <p className="hint">The knowledge base holds nothing for this question.</p>}
      {s.answer && <div className="ai-answer"><Markdown text={s.answer} /></div>}
      <VerificationStatus v={s.verification} />
      {s.lender_issues.length > 0 && <p className="err">Caught in the first draft: {s.lender_issues.join("; ")}</p>}
    </section>
  );
}

export default function AIPlayground() {
  const [rules, setRules] = useState([]);
  const [cat, setCat] = useState(null);
  const [cost, setCost] = useState(null);
  const [question, setQuestion] = useState("");
  const [d, setD] = useState(BLANK);
  const [target, setTarget] = useState("");
  const [accept, setAccept] = useState(false);
  const [out, setOut] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.aiRules("response"), api.aiRules("lender")]).then(([a, b]) => setRules([...a.rules, ...b.rules])).catch((x) => setError(x.message));
    api.aiRuleCatalogue().then(setCat).catch((x) => setError(x.message));
    api.aiPlaygroundEstimate().then(setCost).catch(() => {});
  }, []);

  const versions = rules.flatMap((r) => r.versions.filter((v) => v.state !== "published").map((v) => ({
    value: `${r.id}:${v.version}`, label: `${r.name}: v${v.version} (${v.state})` })));
  const hasCustomer = Object.values(d).some(Boolean);

  async function run(useAi) {
    setBusy(true);
    setError("");
    setOut(null);
    const [rule_id, version] = target ? target.split(":") : [];
    try {
      setOut(await api.aiPlayground({ question, details: hasCustomer ? d : {}, use_ai: useAi, accepted_cost: useAi && accept,
                                      target: target ? { rule_id, version: Number(version) } : null }));
      setAccept(false);
    } catch (x) { setError(x.message); } finally { setBusy(false); }
  }
  const field = (k, label, options) => (
    <label key={k}>{label}
      {options ? (
        <select value={d[k]} onChange={(e) => setD({ ...d, [k]: e.target.value })}><option value="">Not given</option>{options.map((o) => <option key={o}>{o}</option>)}</select>
      ) : <input type="text" maxLength={60} value={d[k]} onChange={(e) => setD({ ...d, [k]: e.target.value })} />}
    </label>
  );

  if (!cat) return <div className="skeleton" />;
  return (
    <div className="ai-page">
      <p className="ai-engine">Use made-up customers only. Nothing here is saved to a chat, a case, the answer log or anyone's usage. Partner documents cannot be opened here, so this tests New Chat and lender matching.</p>
      <form className="inline-form" onSubmit={(e) => { e.preventDefault(); run(false); }}>
        <label className="ai-wide">Question<textarea rows={3} required minLength={3} maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)}
                                                     placeholder="Which lenders suit this customer?" /></label>
        <h4 className="ai-sub">Made-up customer (optional)</h4>
        <div className="form-grid">
          {field("loan_type", "Loan product", cat.products)}
          {field("employment", "Employment", ["Salaried", "Self-employed business", "Self-employed professional"])}
          {field("monthly_income", "Monthly income")}{field("loan_amount", "Loan amount")}{field("cibil", "CIBIL")}
          {field("existing_emi", "Existing EMIs")}{field("property_type", "Property type")}{field("property_location", "City")}
        </div>
        <label className="ai-wide">Compare the published rules with
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Published rules only</option>
            {versions.map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}
          </select>
        </label>
        <div className="row-gap">
          <button className="btn btn-primary btn-sm" disabled={busy || question.length < 3}>{busy ? "Working…" : "Preview (free, no AI)"}</button>
        </div>
        {cost && (
          <div className="ai-cost">
            <label><input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
              Write real answers: about ₹{cost.inr} from the monthly AI budget ({cost.basis}).</label>
            <button type="button" className="btn btn-ghost btn-sm" disabled={busy || !accept || question.length < 3} onClick={() => run(true)}>Run with AI</button>
          </div>
        )}
        {error && <p className="err" role="alert">{error}</p>}
      </form>
      {out && (
        <div className={`ai-sides${out.after ? " two" : ""}`}>
          <Side title="Published rules" s={out.before} />
          <Side title="With this draft" s={out.after} />
        </div>
      )}
    </div>
  );
}
