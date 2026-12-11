import { useState } from "react";
import { calculatorGroups, calculatorPath } from "./calculators.js";
import copilotArt from "./loan-copilot-feature.webp";
import "./marketplaceHome.css";

const shortcuts = [
  { title: "Explore loans", items: [
    ["Personal Loan", "₹", "/marketplace/personal-loan"],
    ["Business Loan", "↗", "/marketplace/business-loan"],
    ["Home Loan", "⌂", "/marketplace/home-loan"],
    ["Loan Against Property", "▤", "/marketplace/loan-against-property"],
  ] },
  { title: "Credit health and loan planning", items: [
    ["Credit Score", "◉", "/marketplace/credit-score"],
    ["Personal Loan EMI", "%", calculatorPath("personal-loan-emi")],
    ["Home Loan Eligibility", "✓", calculatorPath("home-loan-eligibility")],
    ["Loan Prepayment", "↘", calculatorPath("home-loan-prepayment")],
  ] },
  { title: "Savings and investment tools", items: [
    ["Fixed Deposit", "₹", calculatorPath("fixed-deposit")],
    ["SIP", "↗", calculatorPath("sip")],
    ["Daily SIP", "◷", calculatorPath("daily-sip")],
    ["GST", "▤", calculatorPath("gst")],
  ] },
];

const features = [
  { title: "Understand your credit score", copy: "See what lenders look for in a credit report.", action: "Explore credit score", href: "/marketplace/credit-score", icon: "◉", color: "credit" },
  { title: "Estimate your monthly EMI", copy: "See how rate and tenure affect your monthly payment.", action: "Calculate EMI", href: "/marketplace/emi-calculator", icon: "%", color: "emi" },
  { title: "Plan your home loan", copy: "Check what to budget before you start looking.", action: "Explore home loans", href: "/marketplace/home-loan", icon: "⌂", color: "home" },
];

const featuredProducts = [
  ["Personal Loan", "Compare repayment terms, fees and the monthly cost before borrowing.", "₹", "/marketplace/personal-loan"],
  ["Loan Against Property", "Understand the costs and obligations of borrowing against an owned property.", "▤", "/marketplace/loan-against-property"],
  ["Home Loan", "Budget for a down payment and estimate a comfortable EMI.", "⌂", "/marketplace/home-loan"],
  ["Business Loan", "Explore funding for working capital and expansion.", "↗", "/marketplace/business-loan"],
];

export default function MarketplaceHome({ products, productUrl, accountHref, signedIn }) {
  const [slide, setSlide] = useState(0);
  const [search, setSearch] = useState("");
  const query = search.trim().toLowerCase();
  const matches = query ? products.filter(({ name, description }) =>
    `${name} ${description}`.toLowerCase().includes(query)) : [];
  const feature = features[slide];

  return <>
    <div className="mp-wrap">
      <section className="mph-hero">
        <div>
          <p className="mph-hero-intro">Make informed financial decisions</p>
          <h1>Loans and financial tools</h1>
          <p>Explore borrowing options, understand your credit and estimate what you can afford.</p>
          <a className="mph-text-link" href="#products">Browse products <span aria-hidden="true">→</span></a>
        </div>
        <div className="mph-promotion">
          <div className={`mph-slide mph-slide-${feature.color}`} aria-live="polite">
            <div>
              <h2>{feature.title}</h2>
              <p>{feature.copy}</p>
              <a href={feature.href}>{feature.action} <span aria-hidden="true">→</span></a>
            </div>
            <span className="mph-slide-symbol" aria-hidden="true">{feature.icon}</span>
          </div>
          <div className="mph-slide-buttons" aria-label="Homepage highlights">
            {features.map(({ title }, i) => <button key={title} type="button" aria-label={title}
              aria-pressed={slide === i} onClick={() => setSlide(i)} />)}
          </div>
        </div>
      </section>

      <div className="mph-shortcuts" id="products">
        {shortcuts.map(({ title, items }) => <section key={title}>
          <h2>{title}</h2>
          <div className="mph-shortcut-grid">
            {items.map(([label, icon, href]) => <a key={label} href={href}>
              <span aria-hidden="true">{icon}</span>{label}
            </a>)}
          </div>
        </section>)}
      </div>

      <section className="mph-copilot">
        <div className="mph-copilot-art"><img src={copilotArt} alt="" loading="lazy" decoding="async" /></div>
        <div>
          <h2>Get guidance with Loan Copilot</h2>
          <ul><li>Work through questions about your loan needs</li><li>Understand what to prepare before you apply</li><li>Return to your saved conversations</li></ul>
          <a className="mp-button" href={accountHref}>{signedIn ? "Open Copilot" : "Sign in to Copilot"}</a>
        </div>
      </section>

      <section className="mph-search">
        <label htmlFor="marketplace-product-search">Find a financial product</label>
        <input id="marketplace-product-search" type="search" placeholder="Search for loans, credit score or tools"
          value={search} onChange={(event) => setSearch(event.target.value)} />
        {query && <div className="mph-search-results" aria-live="polite">
          {matches.length ? matches.map(({ slug, name }) => <a key={slug} href={productUrl(slug)}>{name} <span aria-hidden="true">→</span></a>)
            : <p>No products match your search.</p>}
        </div>}
      </section>

      <section className="mph-featured">
        <h2>Find the right product for your plans</h2>
        <div className="mph-featured-grid">
          {featuredProducts.map(([title, copy, icon, href]) => <article key={title}>
            <span className="mph-product-art" aria-hidden="true">{icon}</span>
            <div><h3>{title}</h3><p>{copy}</p><a className="mph-text-link" href={href}>Explore {title.toLowerCase()} <span aria-hidden="true">→</span></a></div>
          </article>)}
        </div>
      </section>
    </div>

    <section className="mph-calculators">
      <div className="mp-wrap">
        <h2>Plan with financial calculators</h2>
        <p>Estimate repayments, check your borrowing budget or model savings.</p>
        <div className="mph-calculator-grid">
          {[calculatorGroups[1], calculatorGroups[2], calculatorGroups[0]].map(({ title, icon, tools }) => <article key={title}>
            <h3><span aria-hidden="true">{icon}</span>{title}</h3>
            {tools.slice(0, 4).map(({ name, slug }) => <a key={slug} href={calculatorPath(slug)}>{name}<span aria-hidden="true">→</span></a>)}
          </article>)}
        </div>
      </div>
    </section>

    <section className="mp-wrap mp-section mp-faq" id="marketplace-help">
      <h2>Frequently asked questions</h2>
      <details><summary>Can I use the calculators without signing in?</summary><p>Yes. You can browse the marketplace and access public calculators as a guest.</p></details>
      <details><summary>What should I compare before taking a loan?</summary><p>Compare the interest rate, processing fees, repayment term and total cost. Check how the monthly payment fits your budget.</p></details>
      <details><summary>Where can I access Loan Copilot?</summary><p>Use <a href={accountHref}>{signedIn ? "Open Copilot" : "Sign In"}</a> to access your workspace.</p></details>
    </section>
  </>;
}
