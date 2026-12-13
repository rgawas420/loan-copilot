import { useRef, useState } from "react";
import EmiCalculator from "./EmiCalculator.jsx";
import { annuityFactor, calculatorPath, estimateLoanEligibility, loanEligibilityAssumptions } from "./calculators.js";
import { businessLoanPage as page } from "./businessLoanPage.js";
import { TabArrows, useSectionTabs } from "./sectionTabs.jsx";
import art from "./loan-copilot-feature.webp";
import "./personalLoan.css";
import "./businessLoanPage.css";

// The dedicated Business Loan page at /marketplace/business-loan. It reuses the shared main-loan-page styles
// (personalLoan.css: tables, offer cards, FAQ, phone tab bar) and adds its own (businessLoanPage.css, "blp-").
// Every word and figure comes from businessLoanPage.js.

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const lakhs = (value) => value >= 100 ? `₹${value / 100} crore` : `₹${value} lakh`;
const shortRupees = (value) => value >= 10000000 ? `₹${+(value / 10000000).toFixed(2)} crore` : `₹${+(value / 100000).toFixed(2)} lakh`;
const emiOf = (amount, rate, months) => amount / annuityFactor(rate / 1200, months);

const sectionLinks = [
  ["blp-offers", "Compare offers"], ["blp-emi", "EMI calculator"], ["blp-types", "Types"], ["blp-schemes", "Government schemes"],
  ["blp-rates", "Interest rates"], ["blp-eligibility", "Eligibility"], ["blp-documents", "Documents"],
  ["blp-fees", "Fees and charges"], ["blp-faq", "FAQs"],
];

const QUICK_RATE = 16;            // the quick check's assumed rate; the full calculator lets the user change it

function QuickCheck({ accountHref }) {
  const [income, setIncome] = useState("150000");
  const [existing, setExisting] = useState("20000");
  const [years, setYears] = useState("3");
  const valid = Number(income) > 0 && Number(income) <= 100000000 && Number(existing) >= 0 && existing !== "";
  const estimate = valid ? estimateLoanEligibility({
    age: 35, desired: 1e10, income: Number(income), existingEmi: Number(existing), annualRate: QUICK_RATE, tenure: Number(years) * 12,
  }) : null;
  return <form className="blp-quick" aria-labelledby="blp-quick-title" onSubmit={(event) => event.preventDefault()}>
    <p className="blp-quick-tag">Free · no credit check</p>
    <h2 id="blp-quick-title">How much could your business borrow?</h2>
    <label>Monthly business profit (₹)
      <input type="number" min="1" inputMode="numeric" value={income} onChange={(event) => setIncome(event.target.value)} />
    </label>
    <label>Existing EMIs a month (₹)
      <input type="number" min="0" inputMode="numeric" value={existing} onChange={(event) => setExisting(event.target.value)} />
    </label>
    <label>Repayment period
      <select value={years} onChange={(event) => setYears(event.target.value)}>
        {[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>{value} {value === 1 ? "year" : "years"}</option>)}
      </select>
    </label>
    <output aria-live="polite">
      {!valid ? "Enter your monthly profit and existing EMIs." :
        estimate.principal > 0 ? <><span>Estimated loan amount</span><strong>{shortRupees(estimate.principal)}</strong>
          <span>EMI about {rupees.format(estimate.emi)} a month at {QUICK_RATE}%</span></> :
        "Your existing EMIs already use the share of profit lenders usually allow. Reducing them would free up room."}
    </output>
    <a className="mp-button" href={accountHref}>Get help with your application <span aria-hidden="true">→</span></a>
    <p className="blp-quick-note">Assumes up to {loanEligibilityAssumptions.debtShare * 100}% of monthly profit goes to all EMIs. Lenders set their own limits. <a href={calculatorPath("business-loan-eligibility")}>Use the full calculator</a></p>
  </form>;
}

const timeFilters = [["all", "Any time"], ["2", "Up to 2 days"], ["7", "Up to 7 days"], ["longer", "More than 7 days"]];
const sortOptions = [["default", "Default"], ["rate", "Lowest interest rate"], ["fee", "Lowest processing fee"], ["max", "Highest loan amount"]];

function Offers() {
  const [time, setTime] = useState("all");
  const [sort, setSort] = useState("default");
  const [expanded, setExpanded] = useState(false);
  const list = page.offers.filter(({ days }) => time === "all" || (time === "longer" ? days > 7 : days <= Number(time)));
  if (sort === "max") list.sort((a, b) => b.max - a.max);
  else if (sort !== "default") list.sort((a, b) => a[sort] - b[sort]);
  const radios = (name, options, value, set) => options.map(([key, text]) => <label key={key}>
    <input type="radio" name={name} value={key} checked={value === key} onChange={() => set(key)} />{text}
  </label>);
  return <section id="blp-offers" className="pl-section">
    <h2>Compare business loan offers</h2>
    <p>Sample offers by type of lender, to compare cost, size and speed. They are illustrations, not live quotes; your rate depends on your business and credit profile.</p>
    <div className="pl-comparison">
      <aside className="pl-filters" aria-label="Filter sample offers">
        <div className="pl-filter-title"><h3>Filters</h3>
          <button type="button" onClick={() => { setTime("all"); setSort("default"); setExpanded(false); }}>Clear all</button>
        </div>
        <fieldset><legend>Processing time</legend>{radios("blp-time", timeFilters, time, setTime)}</fieldset>
        <fieldset><legend>Sort by</legend>{radios("blp-sort", sortOptions, sort, setSort)}</fieldset>
      </aside>
      <div>
        <p className="pl-results-count" role="status">{list.length} sample {list.length === 1 ? "offer" : "offers"}</p>
        <div className="pl-offer-list">
          {list.slice(0, expanded ? list.length : 6).map((offer) => <article className="pl-offer" key={offer.id}>
            <h3><span aria-hidden="true">{offer.id}</span>{offer.name}<small className="blp-sample">Sample</small></h3>
            <dl>
              <div><dt>Processing time</dt><dd>{offer.days === 1 ? "1 day" : `${offer.days} days`}</dd></div>
              <div><dt>Interest rate</dt><dd>{offer.rate}% onwards</dd></div>
              <div><dt>Processing fee</dt><dd>{offer.fee === 0 ? "Nil" : `Up to ${offer.fee}%`}</dd></div>
              <div><dt>Max loan amount</dt><dd>{lakhs(offer.max)}</dd></div>
            </dl>
            <a href="#blp-next">Get application help <span aria-hidden="true">→</span></a>
          </article>)}
        </div>
        {list.length === 0 && <p>No sample offers match. Try another processing time.</p>}
        {list.length > 6 && <button className="pl-outline" type="button" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer offers" : "Show more offers"}
        </button>}
      </div>
    </div>
  </section>;
}

function Table({ head, rows, caption }) {
  return <div className={head.length > 2 ? "blp-table blp-table-wide" : "blp-table"} role="region" aria-label={caption} tabIndex={0}>
    <table>
      <thead><tr>{head.map((cell, index) => <th key={index} scope="col">{cell}</th>)}</tr></thead>
      <tbody>{rows.map(([first, ...rest], row) => <tr key={row}><th scope="row">{first}</th>{rest.map((cell, index) => <td key={index}>{cell}</td>)}</tr>)}</tbody>
    </table>
  </div>;
}

const Terms = ({ items }) => <dl className="blp-terms">
  {items.map(([term, text]) => <div key={term}><dt>{term}</dt><dd>{text}</dd></div>)}
</dl>;

export default function BusinessLoanPage({ accountHref }) {
  const { hero, emiExample } = page;
  const tabs = useRef(null);
  const [barFolded, setBarFolded] = useState(() => {
    try { return sessionStorage.getItem("mp-bottom-bar") === "folded"; } catch { return false; }
  });
  const foldBar = () => {
    setBarFolded(!barFolded);
    try { sessionStorage.setItem("mp-bottom-bar", barFolded ? "open" : "folded"); } catch { /* storage blocked: fold for this page only */ }
  };
  useSectionTabs(tabs);

  return <div className="pl blp">
    <section className="pl-hero blp-hero">
      <div className="mp-wrap blp-hero-grid">
        <div className="blp-hero-copy">
          <h1>{hero.title}</h1>
          <p>{hero.copy}</p>
          <ul className="blp-facts" aria-label="Business loan at a glance">
            {hero.facts.map(([icon, label, value]) => <li key={label}>
              <span aria-hidden="true">{icon}</span><div><strong>{label}</strong><small>{value}</small></div>
            </li>)}
          </ul>
          <a className="mp-button" href="#blp-offers">Compare loan offers <span aria-hidden="true">→</span></a>
        </div>
        <QuickCheck accountHref={accountHref} />
      </div>
    </section>

    <nav className="pl-jump" aria-label="On this page" ref={tabs}>
      <div className="mp-wrap" data-tabs>{sectionLinks.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</div>
      <TabArrows />
    </nav>

    <div className="mp-wrap pl-body">
      <nav className="pl-breadcrumb" aria-label="Breadcrumb"><a href="/">Home</a><span> / Business Loan</span></nav>

      <Offers />

      <section className="pl-section blp-what">
        <div>
          <h2>What is a business loan?</h2>
          {page.what.map((text) => <p key={text}>{text}</p>)}
        </div>
        <img src={art} alt="" decoding="async" />
      </section>

      <div className="pl-guide-layout">
        <div>
          <section className="pl-section">
            <h2>Features of business loans</h2>
            <p>The main terms to compare before you choose a business loan.</p>
            <Terms items={page.features} />
          </section>
        </div>
        <aside className="blp-helps" aria-labelledby="blp-helps-title">
          <h2 id="blp-helps-title">How 9paisa helps</h2>
          <ul>{page.helps.map(([icon, title, text]) => <li key={title}><span aria-hidden="true">{icon}</span><div><strong>{title}</strong><p>{text}</p></div></li>)}</ul>
          <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
        </aside>
      </div>

      <section id="blp-emi" className="pl-section pl-emi">
        <h2>Business loan EMI calculator</h2>
        <p>Enter the amount, interest rate and repayment period. Check the EMI against your slowest trading months, not only your best ones.</p>
        <EmiCalculator presets={[5, 10, 25, 50, 100]} start={{ amount: 1000000, rate: 16, months: 36 }} />
        <h3>EMI examples at {emiExample.rate}% a year</h3>
        <Table caption="EMI examples" head={["Loan amount", "Tenure", "Monthly EMI", "Total interest", "Total repayment"]}
          rows={emiExample.amounts.flatMap((amount) => emiExample.years.map((years) => {
            const emi = emiOf(amount, emiExample.rate, years * 12);
            return [shortRupees(amount), `${years} years`, rupees.format(emi), rupees.format(emi * years * 12 - amount), rupees.format(emi * years * 12)];
          }))} />
        <p className="blp-note">Illustration only, excluding fees and taxes.</p>
      </section>

      <section id="blp-types" className="pl-section">
        <h2>Types of business loans in India</h2>
        <p>Lenders offer different products for different needs. Pick the one that matches what the money is for and how you will repay it.</p>
        <div className="blp-cards">
          {page.types.map(([title, text, href]) => {
            const body = <><h3>{title}</h3><p>{text}</p></>;
            return href ? <a key={title} href={href}>{body}<span className="blp-more">Learn more <span aria-hidden="true">→</span></span></a> : <div key={title}>{body}</div>;
          })}
        </div>
      </section>

      <section className="pl-section">
        <h2>Unsecured vs secured business loans</h2>
        <p>The main difference is whether you pledge an asset. That changes the amount, rate, tenure and risk.</p>
        <Table caption="Unsecured and secured business loans compared" head={page.securedVsUnsecured.head.map((cell) => cell || "Feature")} rows={page.securedVsUnsecured.rows} />
      </section>

      <section id="blp-schemes" className="pl-section">
        <h2>Government loan schemes for small businesses</h2>
        <p>Central government schemes help micro and small businesses borrow with little or no collateral. Banks and other lenders give the loans; the scheme sets who qualifies.</p>
        <Table caption="Government loan schemes" head={["Scheme", "Who it is for", "Key benefit"]}
          rows={page.schemes.map((scheme) => scheme.slice(0, 3))} />
        <div className="blp-schemes">
          {page.schemeDetails.map(({ title, copy, list }) => <article key={title}>
            <h3>{title}</h3><p>{copy}</p><ul>{list.map((item) => <li key={item}>{item}</li>)}</ul>
          </article>)}
        </div>
        <p className="blp-note">Scheme limits and subsidies change. Confirm current terms with your bank or the scheme’s official portal. {page.schemes.filter(([, , , href]) => href).map(([name, , , href], index) => <span key={href}>{index ? " · " : ""}<a href={href}>{name.replace(/ \(.*\)/, "")}</a></span>)}</p>
      </section>

      <section id="blp-rates" className="pl-section">
        <h2>Business loan interest rates</h2>
        <p>Rates range from about 9% a year for secured and scheme-backed loans to 30% or more for small, short unsecured loans. Your rate depends on the factors below.</p>
        <h3>What affects your interest rate</h3>
        <Terms items={page.rateFactors} />
        <h3>Typical rates by type of lender</h3>
        <Table caption="Typical business loan rates by type of lender" head={["Lender type", "Rate a year", "Notes"]} rows={page.rateRanges} />
        <p className="blp-note">Indicative ranges, not quotes. Every lender must give you a Key Facts Statement with the annual percentage rate (APR) and all charges before you sign: compare those.</p>
      </section>

      <section id="blp-eligibility" className="pl-section">
        <h2>Eligibility criteria for a business loan</h2>
        <p>Criteria vary by lender and loan type. These are the most common.</p>
        <Table caption="Business loan eligibility" head={["Criteria", "Usual requirement"]} rows={page.eligibility} />
      </section>

      <section className="pl-section">
        <h2>How much business loan can I get?</h2>
        <p>The amount depends on several things together. The quick check at the top of this page gives a first estimate.</p>
        <Terms items={page.amountFactors} />
        <p><a href={calculatorPath("business-loan-eligibility")}>Estimate your amount with the eligibility calculator <span aria-hidden="true">→</span></a></p>
      </section>

      <section id="blp-documents" className="pl-section">
        <h2>Documents required for a business loan</h2>
        <p>The exact list depends on your business type and the loan. Having these ready speeds up approval.</p>
        <Table caption="Documents required" head={["Requirement", "Documents"]} rows={page.documents} />
      </section>

      <section className="pl-section">
        <h2>How to apply for a business loan</h2>
        <ol>{page.apply.map((step) => <li key={step}>{step}</li>)}</ol>
      </section>

      <section className="pl-section">
        <h2>Things to know before applying</h2>
        <Terms items={page.thingsToKnow} />
      </section>

      <section className="pl-section">
        <h2>How long does it take to get a business loan?</h2>
        <p>Times vary by lender and loan. A complete, consistent file is the biggest thing you control.</p>
        <ol className="blp-timeline">{page.timeline.map(([step, text]) => <li key={step}><strong>{step}</strong><p>{text}</p></li>)}</ol>
      </section>

      <section id="blp-fees" className="pl-section">
        <h2>Business loan fees and charges</h2>
        <p>Besides interest, lenders charge fees that add to the cost. Ask for all of them in writing.</p>
        <Table caption="Business loan fees and charges" head={["Charge", "What to expect"]} rows={page.fees} />
      </section>

      <section className="pl-section">
        <h2>Business loans for different businesses</h2>
        <div className="blp-cards blp-segments">
          {page.segments.map(([title, points, href]) => <div key={title}>
            <h3>{title}</h3><ul>{points.map((point) => <li key={point}>{point}</li>)}</ul>
            {href && <a className="blp-more" href={href}>Learn more <span aria-hidden="true">→</span></a>}
          </div>)}
        </div>
      </section>

      <section className="pl-section">
        <h2>How to choose the right business loan</h2>
        <Table caption="Choosing a business loan" head={["If your priority is", "Consider"]} rows={page.choose} />
      </section>

      <section className="pl-section">
        <h2>How to improve your approval chances</h2>
        <Terms items={page.improve} />
      </section>

      <aside id="blp-next" className="pl-next blp-next">
        <div>
          <h2>Ready to prepare your application?</h2>
          <p>Loan Copilot works through your business’s numbers with you, lists the documents your lender will ask for and flags gaps before you apply.</p>
        </div>
        <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
      </aside>

      <section id="blp-faq" className="pl-faq pl-section">
        <h2>Business loan FAQs</h2>
        {page.faq.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
      </section>

      <section className="pl-section">
        <h2>Business loan guides and tools</h2>
        <div className="pl-guides">{page.guides.map(([title, copy, href, icon]) => <a key={href} href={href}>
          <span aria-hidden="true">{icon}</span><h3>{title}</h3><p>{copy}</p>
        </a>)}</div>
      </section>
    </div>

    <div className="pl-bottom" data-folded={barFolded ? "" : undefined}>
      <button type="button" className="pl-bottom-handle" aria-expanded={!barFolded} aria-controls="pl-bottom-content"
        aria-label={barFolded ? "Show the EMI shortcut" : "Hide the EMI shortcut"} onClick={foldBar}><span aria-hidden="true" /></button>
      <div className="mp-wrap" id="pl-bottom-content"><span>Planning a business loan?</span><a href="#blp-emi">Estimate your EMI <span aria-hidden="true">→</span></a></div>
    </div>
  </div>;
}
