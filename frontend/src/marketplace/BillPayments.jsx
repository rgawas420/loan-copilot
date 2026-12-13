import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { estimateCardRepayment } from "./calculators.js";
import { billPath, billPayments } from "./billPayments.js";
import "./loanEligibility.css";
import "./planningCalculators.css";
import { Editable, FaqItems, H1, Intro } from "./seoContent.jsx";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);
const percent = (value) => `${value}%`;

function Notice() {
  return <div className="bp-notice" role="note">
    <span aria-hidden="true">i</span>
    <p><strong>9paisa does not take bill payments.</strong> This page explains how to pay and what to check. Pay only through your biller, your own bank's app or net banking, or a Bharat Connect channel. Never share your card PIN, CVV or OTP with anyone who calls about a bill.</p>
  </div>;
}

function BillCard({ slug, name, icon, summary }) {
  return <a className="bp-card" href={billPath(slug)}>
    <strong><span aria-hidden="true">{icon}</span>{name}</strong>
    <p>{summary}</p>
    <em>Read the guide <span aria-hidden="true">→</span></em>
  </a>;
}

function MinimumDueCalculator() {
  const [balance, setBalance] = useState(50000);
  const [monthlyRate, setMonthlyRate] = useState(3.5);
  const [minPercent, setMinPercent] = useState(5);
  const result = estimateCardRepayment({ balance, monthlyRate, minPercent });
  const years = Math.floor(result.months / 12);
  const months = result.months % 12;
  const time = [years && `${years} yr`, months && `${months} mo`].filter(Boolean).join(" ") || "—";
  return <section className="bp-calc" aria-labelledby="bp-calc-heading">
    <h2 id="bp-calc-heading">Minimum due or total due: what it costs</h2>
    <p>See how long a balance takes to clear if you pay only the minimum due each month and stop using the card.</p>
    <div className="hle-panel">
      <div className="hle-controls">
        <CalculatorSlider label="Statement balance" value={balance} min={1000} max={500000} step={1000} format={money} onChange={setBalance} />
        <CalculatorSlider label="Monthly interest rate" value={monthlyRate} min={1} max={4.5} step={0.05} format={percent} onChange={setMonthlyRate} />
        <CalculatorSlider label="Minimum due share" value={minPercent} min={2} max={10} step={0.5} format={percent} onChange={setMinPercent} />
      </div>
      <div className="hle-summary">
        <div className="hle-result">
          <div>
            <h2>Interest if you pay only the minimum</h2>
            <output aria-live="polite">{result.finished ? money(result.interest) : "Never fully repaid"}</output>
            <p>{result.finished ? `Cleared in ${time}, paying ${money(result.paid)} in all` : "The minimum due does not cover the interest at these settings."}</p>
          </div>
        </div>
        <dl className="hle-breakdown">
          <div><dt>This month's minimum due</dt><dd>{money(result.firstMinimum)}</dd></div>
          <div><dt>Interest next cycle after paying the minimum</dt><dd>{money(result.oneCycleInterest)}</dd></div>
          <div><dt>Interest if you pay the total due</dt><dd>{money(0)}</dd></div>
        </dl>
        <p className="hle-assumptions"><strong>Estimate assumptions.</strong> No new spending, the minimum due is the chosen share of the balance (at least ₹200), and 18% GST is added to interest. Issuers may also charge interest from each purchase date and late fees, so the real cost can be higher.</p>
      </div>
    </div>
  </section>;
}

export function BillPaymentsHub() {
  return <section className="mp-wrap bp">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <span>Bill Payments</span></nav>
    <H1>Bill Payments</H1>
    <Intro className="bp-lead">Guides for paying common bills on time and spotting charges that should not be there. Choose a bill to see where to pay, what to check and answers to common questions.</Intro>
    <Notice />
    <div className="bp-grid">{billPayments.map((bill) => <BillCard key={bill.slug} {...bill} />)}</div>
    <div className="bp-sections">
      <Editable block="bp-ways" label="Ways to pay a bill">
        <h2>Ways to pay a bill</h2>
        <ul>
          <li>The biller's own app or website: your card issuer, lender, power distributor, mobile operator or broadband provider. The payment usually shows on your account fastest this way.</li>
          <li>Your bank's bill-pay section: add the biller once in net banking or the bank's app, then pay each month or set a standing instruction.</li>
          <li>Bharat Connect (formerly Bharat BillPay): a bill payment network run under NPCI and used by many banks and payment apps. Look for its logo and keep the reference number it gives you.</li>
          <li>Auto-pay: an auto-debit or e-mandate from your own account pays on time without reminders. Check each bill before the debit date so a wrong charge is not paid automatically.</li>
        </ul>
      </Editable>
      <Editable block="bp-safely" label="Pay safely">
        <h2>Pay safely</h2>
        <ul>
          <li>Type the biller's or bank's address yourself instead of following links in messages that say a service will be cut off tonight.</li>
          <li>No genuine biller asks for your OTP, card PIN or CVV over a call, or asks you to install a screen-sharing app.</li>
          <li>Pay a day or two before the due date. A payment sent on the last day may be credited after it.</li>
          <li>If money left your account but the bill shows unpaid, raise a complaint with your bank or payment app using the transaction reference, and report fraud on helpline 1930.</li>
        </ul>
      </Editable>
    </div>
  </section>;
}

export default function BillPaymentPage({ slug }) {
  const bill = billPayments.find((item) => item.slug === slug);
  if (!bill) return <BillPaymentsHub />;
  return <section className="mp-wrap bp">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href={billPath()}>Bill Payments</a> / <span>{bill.name}</span></nav>
    <H1>{bill.name} Payment Guide</H1>
    <Intro className="bp-lead">{bill.intro}</Intro>
    <Notice />
    <div className="bp-sections">
      <section><h2>How to pay</h2><ol>{bill.how.map((step) => <li key={step}>{step}</li>)}</ol></section>
      <section><h2>What to check before paying</h2><ul>{bill.checks.map((item) => <li key={item}>{item}</li>)}</ul></section>
    </div>
    {bill.calculator && <MinimumDueCalculator />}
    <section className="bp-faq"><h2>FAQs</h2>
      <FaqItems items={bill.faq} />
    </section>
    <section className="bp-related"><h2>Related tools and guides</h2>
      <div className="bp-grid">
        {bill.related.map(([name, href]) => <a key={href} className="bp-card" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}
        {billPayments.filter((item) => item.slug !== slug).slice(0, 2).map((item) => <BillCard key={item.slug} {...item} />)}
      </div>
    </section>
  </section>;
}
