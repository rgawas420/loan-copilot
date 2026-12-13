import { useRef, useState } from "react";
import { annuityFactor, calculatorPath, estimateLoanEligibility, loanEligibilityAssumptions } from "./calculators.js";
import { TabArrows, useSectionTabs } from "./sectionTabs.jsx";
import "./personalLoan.css";
import "./longLoanPage.css";
import { Editable, FaqItems, H1, Intro } from "./seoContent.jsx";

// Shared parts of the long-form loan pages (BusinessLoanPage.jsx, HomeLoanPage.jsx). They build on the main loan
// page styles (personalLoan.css, ".pl-") and add their own (longLoanPage.css, ".blp-"). Each page passes its own
// words and settings; nothing here is specific to one loan.

export const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
export const lakhs = (value) => value >= 100 ? `₹${+(value / 100).toFixed(2)} crore` : `₹${value} lakh`;
export const shortRupees = (value) => value >= 10000000 ? `₹${+(value / 10000000).toFixed(2)} crore` : `₹${+(value / 100000).toFixed(2)} lakh`;
export const emiOf = (amount, rate, months) => amount / annuityFactor(rate / 1200, months);

const toNumber = (value) => (value === "" ? NaN : Number(value));

/**
 * Hero card: estimate a loan amount from monthly income and existing EMIs. No personal data is collected.
 * config: { title, incomeLabel, income, existing, years, yearOptions, rate, calculator, incomeWord,
 *           age?: starting age (shows an age field),
 *           propertyShare?: a share, or a function of the property value giving one (shows an optional property value field),
 *           propertyNote?: how the property limit is described in the footnote,
 *           propertyLabel?, propertyPlaceholder?: the optional asset-value field's label and example (default: a property) }
 */
export function QuickCheck({ accountHref, config }) {
  const [income, setIncome] = useState(String(config.income));
  const [existing, setExisting] = useState(String(config.existing));
  const [years, setYears] = useState(String(config.years));
  const [age, setAge] = useState(String(config.age ?? 35));
  const [property, setProperty] = useState(config.property ? String(config.property) : "");
  const values = { income: toNumber(income), existing: toNumber(existing), age: toNumber(age), property: toNumber(property) };
  const valid = values.income > 0 && values.income <= 100000000 && values.existing >= 0 &&
    (!config.age || (values.age >= 18 && values.age <= 70)) && (property === "" || values.property > 0);
  const estimate = valid ? estimateLoanEligibility({
    age: config.age ? values.age : 35, desired: 1e10, income: values.income, existingEmi: values.existing,
    annualRate: config.rate, tenure: Number(years) * 12,
    ...(config.propertyShare && property !== "" ? { propertyValue: values.property,
      propertyShare: typeof config.propertyShare === "function" ? config.propertyShare(values.property) : config.propertyShare } : {}),
  }) : null;
  const shortened = estimate && estimate.months < Number(years) * 12;
  return <form id="blp-quick" className="blp-quick" aria-labelledby="blp-quick-title" onSubmit={(event) => event.preventDefault()}>
    <p className="blp-quick-tag">Free · no credit check</p>
    <h2 id="blp-quick-title">{config.title}</h2>
    <label>{config.incomeLabel}
      <input type="number" min="1" inputMode="numeric" value={income} onChange={(event) => setIncome(event.target.value)} />
    </label>
    <label>Existing EMIs a month (₹)
      <input type="number" min="0" inputMode="numeric" value={existing} onChange={(event) => setExisting(event.target.value)} />
    </label>
    <div className="blp-quick-pair">
      {config.age && <label>Your age
        <input type="number" min="18" max="70" inputMode="numeric" value={age} onChange={(event) => setAge(event.target.value)} />
      </label>}
      <label>Repayment period
        <select value={years} onChange={(event) => setYears(event.target.value)}>
          {config.yearOptions.map((value) => <option key={value} value={value}>{value} {value === 1 ? "year" : "years"}</option>)}
        </select>
      </label>
    </div>
    {config.propertyShare && <label>{config.propertyLabel ?? "Property value (₹, optional)"}
      <input type="number" min="1" inputMode="numeric" value={property} placeholder={config.propertyPlaceholder ?? "e.g. 7500000"} onChange={(event) => setProperty(event.target.value)} />
    </label>}
    <output aria-live="polite">
      {!valid ? `Enter your monthly ${config.incomeWord}, existing EMIs${config.age ? " and an age from 18 to 70" : ""}.` :
        estimate.principal > 0 ? <><span>Estimated loan amount</span><strong>{shortRupees(estimate.principal)}</strong>
          <span>EMI about {rupees.format(estimate.emi)} a month at {config.rate}%{shortened ? `, over ${Math.floor(estimate.months / 12)} years to end by age ${loanEligibilityAssumptions.maxAgeAtRepayment}` : ""}</span></> :
        `Your existing EMIs already use the share of ${config.incomeWord} lenders usually allow. Reducing them would free up room.`}
    </output>
    <a className="mp-button" href={accountHref}>Get help with your application <span aria-hidden="true">→</span></a>
    <p className="blp-quick-note">Assumes up to {loanEligibilityAssumptions.debtShare * 100}% of monthly {config.incomeWord} goes to all EMIs{config.propertyShare ? `, and ${config.propertyNote ?? `a loan of up to ${config.propertyShare * 100}% of the property value`}` : ""}. Lenders set their own limits. <a href={calculatorPath(config.calculator)}>Use the full calculator</a></p>
  </form>;
}

/**
 * Hero card for gold loans: the loan follows the gold's value, not income. The user enters today's price (no live feed).
 * config: { title, rate, months, monthOptions, loanFor(goldValue) -> amount, ltvNote, calculator }
 */
export function GoldCheck({ accountHref, config }) {
  const [grams, setGrams] = useState("50");
  const [purity, setPurity] = useState("22");
  const [price, setPrice] = useState("");
  const [months, setMonths] = useState(String(config.months));
  const g = toNumber(grams), p = toNumber(price);
  const valid = g > 0 && g <= 100000 && p > 0 && p <= 1000000;
  const value = valid ? g * (Number(purity) / 24) * p : 0;
  const amount = valid ? Math.floor(config.loanFor(value)) : 0;
  const emi = valid ? emiOf(amount, config.rate, Number(months)) : 0;
  return <form id="blp-quick" className="blp-quick" aria-labelledby="blp-quick-title" onSubmit={(event) => event.preventDefault()}>
    <p className="blp-quick-tag">Free · no credit check</p>
    <h2 id="blp-quick-title">{config.title}</h2>
    <div className="blp-quick-pair">
      <label>Gold weight (grams)
        <input type="number" min="1" inputMode="decimal" value={grams} onChange={(event) => setGrams(event.target.value)} />
      </label>
      <label>Purity
        <select value={purity} onChange={(event) => setPurity(event.target.value)}>
          {[["24", "24 carat"], ["22", "22 carat"], ["18", "18 carat"]].map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </select>
      </label>
    </div>
    <label>Today’s 24-carat gold price per gram (₹)
      <input type="number" min="1" inputMode="decimal" value={price} placeholder="Check today’s rate" onChange={(event) => setPrice(event.target.value)} />
    </label>
    <label>Repayment period
      <select value={months} onChange={(event) => setMonths(event.target.value)}>
        {config.monthOptions.map((value) => <option key={value} value={value}>{value} months</option>)}
      </select>
    </label>
    <output aria-live="polite">
      {!valid ? "Enter the gold’s weight and today’s 24-carat price per gram." :
        <><span>Estimated loan amount</span><strong>{rupees.format(amount)}</strong>
          <span>Gold value about {rupees.format(value)}; EMI about {rupees.format(emi)} a month at {config.rate}%</span></>}
    </output>
    <a className="mp-button" href={accountHref}>Get help with your application <span aria-hidden="true">→</span></a>
    <p className="blp-quick-note">{config.ltvNote} Lenders test purity and value the gold themselves, net of stones. <a href={calculatorPath(config.calculator)}>Use the full calculator</a></p>
  </form>;
}

/** The "How 9paisa helps" box's default points. */
export const defaultHelps = [
  ["⚖", "Compare sample costs", "See rate, fee and loan size side by side before you speak to a lender."],
  ["✎", "Prepare your file", "Loan Copilot lists the documents your lender will ask for and flags gaps before you apply."],
  ["%", "Free calculators", "EMI and eligibility tools that do not touch your credit score."],
];

const timeFilters = [["all", "Any time"], ["3", "Up to 3 days"], ["7", "Up to 7 days"], ["longer", "More than 7 days"]];
const sortOptions = [["default", "Default"], ["rate", "Lowest interest rate"], ["fee", "Lowest processing fee"], ["max", "Highest loan amount"]];

/** Sample offers by type of lender, with a processing-time filter and sorting. offer: { id, name, rate, fee, max (lakh), days } */
export function Offers({ title, intro, offers }) {
  const [time, setTime] = useState("all");
  const [sort, setSort] = useState("default");
  const [expanded, setExpanded] = useState(false);
  const list = offers.filter(({ days }) => time === "all" || (time === "longer" ? days > 7 : days <= Number(time)));
  if (sort === "max") list.sort((a, b) => b.max - a.max);
  else if (sort !== "default") list.sort((a, b) => a[sort] - b[sort]);
  const radios = (name, options, value, set) => options.map(([key, text]) => <label key={key}>
    <input type="radio" name={name} value={key} checked={value === key} onChange={() => set(key)} />{text}
  </label>);
  return <section id="blp-offers" className="pl-section">
    <h2>{title}</h2>
    <p>{intro}</p>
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

/** A table whose first cell in each row is a row header; 3+ columns scroll sideways on narrow screens. */
export function Table({ head, rows, caption }) {
  return <div className={head.length > 2 ? "blp-table blp-table-wide" : "blp-table"} role="region" aria-label={caption} tabIndex={0}>
    <table>
      <thead><tr>{head.map((cell, index) => <th key={index} scope="col">{cell}</th>)}</tr></thead>
      <tbody>{rows.map(([first, ...rest], row) => <tr key={row}><th scope="row">{first}</th>{rest.map((cell, index) => <td key={index}>{cell}</td>)}</tr>)}</tbody>
    </table>
  </div>;
}

/** Term and explanation pairs. */
export const Terms = ({ items }) => <dl className="blp-terms">
  {items.map(([term, text]) => <div key={term}><dt>{term}</dt><dd>{text}</dd></div>)}
</dl>;

/** EMI examples for several amounts and tenures at one rate. */
export function EmiExamples({ rate, amounts, years }) {
  return <Table caption="EMI examples" head={["Loan amount", "Tenure", "Monthly EMI", "Total interest", "Total repayment"]}
    rows={amounts.flatMap((amount) => years.map((term) => {
      const emi = emiOf(amount, rate, term * 12);
      return [shortRupees(amount), `${term} years`, rupees.format(emi), rupees.format(emi * term * 12 - amount), rupees.format(emi * term * 12)];
    }))} />;
}

/** Hero: title, copy, four facts (or, with hero.points, a row of icon features) and a button on the left; the quick
 * check on the right. */
export function Hero({ hero, buttonLabel, buttonHref = "#blp-offers", children }) {
  return <section className="pl-hero blp-hero">
    <div className="mp-wrap blp-hero-grid">
      <div className="blp-hero-copy">
        <H1>{hero.title}</H1>
        <Intro>{hero.copy}</Intro>
        {hero.points ? <ul className="blp-points" aria-label="Why plan with 9paisa">
          {hero.points.map(([icon, label]) => <li key={label}><span aria-hidden="true">{icon}</span>{label}</li>)}
        </ul> : <ul className="blp-facts" aria-label={`${hero.title} at a glance`}>
          {hero.facts.map(([icon, label, value]) => <li key={label}>
            <span aria-hidden="true">{icon}</span><div><strong>{label}</strong><small>{value}</small></div>
          </li>)}
        </ul>}
        <a className="mp-button" href={buttonHref}>{buttonLabel} <span aria-hidden="true">→</span></a>
      </div>
      {children}
    </div>
  </section>;
}

/** "On this page" links; a sticky, sideways-scrolling tab bar on phones. */
export function JumpNav({ links }) {
  const tabs = useRef(null);
  useSectionTabs(tabs);
  return <nav className="pl-jump" aria-label="On this page" ref={tabs}>
    <div className="mp-wrap" data-tabs>{links.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</div>
    <TabArrows />
  </nav>;
}

/** Sticky bottom bar with an EMI shortcut; phones can fold it down for the rest of the session. */
export function BottomBar({ text, label = "Estimate your EMI", href = "#blp-emi" }) {
  const [folded, setFolded] = useState(() => {
    try { return sessionStorage.getItem("mp-bottom-bar") === "folded"; } catch { return false; }
  });
  const fold = () => {
    setFolded(!folded);
    try { sessionStorage.setItem("mp-bottom-bar", folded ? "open" : "folded"); } catch { /* storage blocked: fold for this page only */ }
  };
  return <div className="pl-bottom" data-folded={folded ? "" : undefined}>
    <button type="button" className="pl-bottom-handle" aria-expanded={!folded} aria-controls="pl-bottom-content"
      aria-label={folded ? "Show the EMI shortcut" : "Hide the EMI shortcut"} onClick={fold}><span aria-hidden="true" /></button>
    <div className="mp-wrap" id="pl-bottom-content"><span>{text}</span><a href={href}>{label} <span aria-hidden="true">→</span></a></div>
  </div>;
}

/** FAQ accordion, final call to action and guide cards: the same closing block on every long page. */
export function Closing({ name, accountHref, next, faq, guides }) {
  return <>
    <aside id="blp-next" className="pl-next blp-next">
      <div><h2>{next[0]}</h2><p>{next[1]}</p></div>
      <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
    </aside>
    <section id="blp-faq" className="pl-faq pl-section">
      <h2>{name} FAQs</h2>
      <FaqItems items={faq} />
    </section>
    <section className="pl-section">
      <h2>{name} guides and tools</h2>
      <div className="pl-guides">{guides.map(([title, copy, href, icon]) => <a key={href} href={href}>
        <span aria-hidden="true">{icon}</span><h3>{title}</h3><p>{copy}</p>
      </a>)}</div>
    </section>
  </>;
}

/** "What is" block: text beside a picture. */
export function WhatIs({ title, paragraphs, art }) {
  return <section className="pl-section blp-what">
    <Editable as="div" block="what-is" label={title}><h2>{title}</h2>{paragraphs.map((text) => <p key={text}>{text}</p>)}</Editable>
    <img src={art} alt="" decoding="async" />
  </section>;
}

/** Features list with the "How 9paisa helps" box beside it. */
export function FeaturesWithHelps({ title, intro, features, helps, accountHref }) {
  return <div className="pl-guide-layout">
    <div>
      <Editable block="features" label={title} className="pl-section"><h2>{title}</h2><p>{intro}</p><Terms items={features} /></Editable>
    </div>
    <aside className="blp-helps" aria-labelledby="blp-helps-title">
      <h2 id="blp-helps-title">How 9paisa helps</h2>
      <ul>{helps.map(([icon, heading, text]) => <li key={heading}><span aria-hidden="true">{icon}</span><div><strong>{heading}</strong><p>{text}</p></div></li>)}</ul>
      <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
    </aside>
  </div>;
}

/** Card grid: [title, text, href|null]; linked cards get a "Learn more". */
export function Cards({ items }) {
  return <div className="blp-cards">
    {items.map(([title, text, href]) => {
      const body = <><h3>{title}</h3><p>{text}</p></>;
      return href ? <a key={title} href={href}>{body}<span className="blp-more">Learn more <span aria-hidden="true">→</span></span></a> : <div key={title}>{body}</div>;
    })}
  </div>;
}

/** Card grid with a bullet list per card: [title, [points], href|null]. */
export function PointCards({ items }) {
  return <div className="blp-cards blp-segments">
    {items.map(([title, points, href]) => <div key={title}>
      <h3>{title}</h3><ul>{points.map((point) => <li key={point}>{point}</li>)}</ul>
      {href && <a className="blp-more" href={href}>Learn more <span aria-hidden="true">→</span></a>}
    </div>)}
  </div>;
}

/** Numbered step cards: [step, text]. */
export const Timeline = ({ steps }) => <ol className="blp-timeline">
  {steps.map(([step, text]) => <li key={step}><strong>{step}</strong><p>{text}</p></li>)}
</ol>;

/** "At a glance" cards: [label, value, icon], each with a large illustrated icon. */
export function Glance({ title, intro, items }) {
  return <section className="pl-section blp-glance">
    <h2>{title}</h2>
    {intro && <p>{intro}</p>}
    {/* wrapped: the phone styles mark every list directly inside a section with check marks */}
    <div><ul>{items.map(([label, value, icon]) => <li key={label}>
      <div><small>{label}</small><strong>{value}</strong></div><span aria-hidden="true">{icon}</span>
    </li>)}</ul></div>
  </section>;
}

/** Highlighted banner with a badge, a short text and up to three checked points. */
export function Promise({ title, badge, copy, points, note }) {
  return <section className="pl-section blp-promise">
    <span className="blp-promise-badge" aria-hidden="true">{badge}</span>
    <div>
      <h2>{title}</h2>
      <p>{copy}</p>
      <ul>{points.map((point) => <li key={point}>{point}</li>)}</ul>
      {note && <p className="blp-note">{note}</p>}
    </div>
  </section>;
}
