import { useEffect, useRef, useState } from "react";
import { calculatorGroups, calculatorPath } from "./calculators.js";
import copilotArt from "./loan-copilot-feature.webp";
import "./marketplaceHome.css";

const calculatorCards = [
  { title: "Loan EMI Calculators", icon: "%", tools: ["personal-loan-emi", "business-loan-emi", "home-loan-emi", "mudra-loan-emi"] },
  { title: "Loan Eligibility Calculators", icon: "✓", tools: ["personal-loan-eligibility", "home-loan-eligibility", "personal-loan-prepayment", "home-loan-prepayment"] },
  { title: "Investment Calculators", icon: "↗", tools: ["fixed-deposit", "post-office-fd", "daily-sip", "sip"] },
];
const calculatorNames = new Map(calculatorGroups.flatMap(({ tools }) => tools.map(({ slug, name }) => [slug, name])));

const shortcuts = [
  { title: "Explore loans", items: [
    ["Personal Loan", "₹", "/marketplace/personal-loan"],
    ["Business Loan", "↗", "/marketplace/business-loan"],
    ["Home Loan", "⌂", "/marketplace/home-loan"],
    ["Loan Against Property", "▤", "/marketplace/loan-against-property"],
  ] },
  { title: "Credit health and loan planning", items: [
    // 4th value: a small badge shown on phones only (honest labels, never offers)
    ["Credit Score", "◉", "/marketplace/credit-score", "Guide"],
    ["Personal Loan EMI", "%", calculatorPath("personal-loan-emi"), "Free tool"],
    ["Home Loan Eligibility", "✓", calculatorPath("home-loan-eligibility")],
    ["Loan Prepayment", "↘", calculatorPath("home-loan-prepayment")],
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

  // phones: swipe the highlight banner left / right
  const touchX = useRef(null);
  const swipeStart = (event) => { touchX.current = event.touches[0].clientX; };
  function swipeEnd(event) {
    if (touchX.current === null) return;
    const dx = event.changedTouches[0].clientX - touchX.current;
    touchX.current = null;
    if (Math.abs(dx) < 40) return;
    setSlide((s) => (s + (dx < 0 ? 1 : -1) + features.length) % features.length);
  }

  // phones: the share of the calculator cards in view, and where it starts, for the progress bar
  const [cardsShown, setCardsShown] = useState(1 / calculatorCards.length);
  const [cardsStart, setCardsStart] = useState(0);
  function onCardsScroll(event) {
    const { scrollLeft, scrollWidth, clientWidth } = event.currentTarget;
    if (!scrollWidth) return;
    setCardsShown(Math.min(1, clientWidth / scrollWidth));
    setCardsStart(Math.min(1 - clientWidth / scrollWidth, scrollLeft / scrollWidth));
  }
  useEffect(() => {
    const grid = document.querySelector(".mph-calculator-grid");
    if (grid) onCardsScroll({ currentTarget: grid });
  }, []);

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
          <div className={`mph-slide mph-slide-${feature.color}`} aria-live="polite" onTouchStart={swipeStart} onTouchEnd={swipeEnd}>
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
            {items.map(([label, icon, href, badge]) => <a key={label} href={href}>
              <span aria-hidden="true">{icon}</span>{label}{badge && <em className="mph-badge"><i className="sr-only">, </i>{badge}</em>}
            </a>)}
          </div>
        </section>)}
      </div>

      <section className="mph-copilot">
        <div className="mph-copilot-art"><img src={copilotArt} alt="" loading="lazy" decoding="async" /></div>
        <div>
          <h2>Get guidance with 9Paisa</h2>
          <ul><li>Work through questions about your loan needs</li><li>Understand what to prepare before you apply</li><li>Return to your saved conversations</li></ul>
          <a className="mp-button" href={accountHref}>{signedIn ? "Open " : "Sign in "}</a>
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

    <section className="mph-calculators" aria-labelledby="mph-calculators-heading">
      <div className="mp-wrap">
        <h2 id="mph-calculators-heading">Plan Smart with Calculators</h2>
        <p>Estimate monthly repayments, check how much you could borrow, or explore how your savings might grow.</p>
        <div className="mph-calculator-grid" onScroll={onCardsScroll}>
          {calculatorCards.map(({ title, icon, tools }) => <article key={title}>
            <h3>{title}<span className="mph-calculator-art" aria-hidden="true">{icon}</span></h3>
            {tools.map((slug) => <a key={slug} href={calculatorPath(slug)}>{calculatorNames.get(slug)}<span className="mph-calculator-arrow" aria-hidden="true" /></a>)}
          </article>)}
        </div>
        {/* phones: the cards scroll sideways; this bar shows how far (hidden above 760px) */}
        <div className="mph-calc-progress" aria-hidden="true"><span style={{ width: `${cardsShown * 100}%`, marginLeft: `${cardsStart * 100}%` }} /></div>
      </div>
    </section>

    <section className="mp-wrap mp-section mp-faq" id="marketplace-help">
      <h2>Frequently asked questions</h2>
      <details><summary>Can I use the calculators without signing in?</summary><p>Yes. You can browse the marketplace and access public calculators as a guest.</p></details>
      <details><summary>What should I compare before taking a loan?</summary><p>Compare the interest rate, processing fees, repayment term and total cost. Check how the monthly payment fits your budget.</p></details>
      <details><summary>Where can I access Loan Copilot?</summary><p>Use <a href={accountHref}>{signedIn ? "Sign Out" : "Sign In"}</a> to access your workspace.</p></details>
    </section>
  </>;
}
