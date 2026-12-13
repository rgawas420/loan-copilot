import { useRef, useState } from "react";
import AccountBand from "./AccountBand.jsx";
import { calculatorGroups, calculatorPath } from "./calculators.js";
import { creditPath } from "./creditScorePages.js";
import { billPath } from "./billPayments.js";
import "./marketplaceHome.css";

// The Marketplace home page ("/"): hero with highlight slides, product tiles, the sign-in panel, Loan Copilot,
// search, 9paisa services, why 9paisa, how it works, calculators, learn / partner cards and FAQs.
// Everything here describes what 9paisa really offers: no lender co-branding, ratings, customer counts or offers.

const tileGroups = [
  { title: "Loans", items: [
    ["Personal Loan", "₹", "/marketplace/personal-loan", "violet", "Free check"],
    ["Business Loan", "↗", "/marketplace/business-loan", "blue", "MSME"],
    ["Home Loan", "⌂", "/marketplace/home-loan", "orange"],
    ["Loan Against Property", "▤", "/marketplace/loan-against-property", "teal"],
    ["Car Loan", "🚗", "/marketplace/loans/car-loan", "blue"],
    ["Two Wheeler Loan", "🛵", "/marketplace/loans/two-wheeler-loan", "pink"],
    ["Gold Loan", "◆", "/marketplace/loans/gold-loan", "amber"],
    ["Education Loan", "🎓", "/marketplace/loans/education-loan", "violet"],
    ["Loan Against Car", "⚙", "/marketplace/loans/loan-against-car", "teal"],
    ["Micro Loan", "✦", "/marketplace/loans/micro-loan", "green"],
  ] },
  { title: "Credit Score & Bill Payments", items: [
    ["Credit Score", "◉", creditPath(), "green", "Guide"],
    ["CIBIL Check by PAN", "◎", creditPath("cibil-score-check-by-pan"), "blue"],
    ["Credit Report", "▦", creditPath("credit-report"), "violet"],
    ["Increase CIBIL Score", "▲", creditPath("how-to-increase-cibil-score"), "orange"],
    ["Dispute Resolution", "⚖", creditPath("credit-score-dispute-resolution"), "teal"],
    ["Credit Card Bill", "▭", billPath("credit-card-bill"), "pink"],
    ["Loan EMI Repayment", "↻", billPath("loan-emi-repayment"), "blue"],
    ["Electricity Bill", "ϟ", billPath("electricity-bill"), "amber"],
    ["Mobile Postpaid", "☏", billPath("mobile-postpaid-bill"), "green"],
    ["Broadband Bill", "⌁", billPath("broadband-bill"), "violet"],
  ] },
  { title: "Calculators & Planning", items: [
    ["EMI Calculator", "%", "/marketplace/emi-calculator", "blue", "Free"],
    ["Personal Loan Eligibility", "✓", calculatorPath("personal-loan-eligibility"), "violet"],
    ["Home Loan Eligibility", "⌂", calculatorPath("home-loan-eligibility"), "orange"],
    ["Loan Prepayment", "↘", calculatorPath("home-loan-prepayment"), "teal"],
    ["Fixed Deposit", "▣", calculatorPath("fixed-deposit"), "green"],
    ["SIP", "↗", calculatorPath("sip"), "blue"],
    ["Daily SIP", "◷", calculatorPath("daily-sip"), "pink"],
    ["NPS", "☂", calculatorPath("nps"), "amber"],
    ["GST", "₹", calculatorPath("gst"), "violet"],
    ["Mutual Fund", "◔", calculatorPath("mutual-fund"), "teal"],
  ] },
];

const slides = [
  { kicker: "Free · no credit check", title: "How much personal loan can you get?", copy: "Check your eligibility from your income and EMIs in a minute.",
    action: "Check eligibility", href: calculatorPath("personal-loan-eligibility"), tone: "violet", art: "gauge" },
  { kicker: "Loan Copilot", title: "Your loan questions, answered", copy: "Ask in English, Hindi or Marathi, by typing or by voice.",
    action: "Ask Loan Copilot", href: "/sign-in", tone: "blue", art: "chat" },
  { kicker: "Credit score", title: "Know what lenders see", copy: "Understand your credit report and how to improve your score.",
    action: "Explore credit score", href: creditPath(), tone: "green", art: "score" },
];

const copilotPoints = [
  ["☺", "Ask about any loan in plain words, in English, Hindi or Marathi, by text or voice."],
  ["▤", "Upload bank statements, ITRs, salary slips or GST returns for a clear analysis in Document Chat."],
  ["✓", "Check your eligibility and see the documents to keep ready before you apply."],
  ["⇩", "Download answers as PDF reports to share or keep."],
];

const services = [
  { title: "Loan Copilot", tag: "For borrowers", tone: "violet", art: "chat",
    points: ["Advisor-style answers to your loan questions", "Eligibility and lender rules explained", "A list of the documents you need"], href: "/sign-in" },
  { title: "Document Chat", tag: "Statements, ITR & GST", tone: "pink", art: "doc",
    points: ["Bank statement analysis with average balances", "ITR, Form 16 and salary slip reading", "Answers you can download as PDF"], href: "/sign-in" },
  { title: "Channel Partner tools", tag: "For DSAs & connectors", tone: "teal", art: "list",
    points: ["A 21-point loan checklist for every case", "Bank Fit Score to compare lenders", "Lender screening and banker contacts"], href: "/sign-in?mode=register" },
  { title: "Banking Partner portal", tag: "For bank & NBFC staff", tone: "blue", art: "bank",
    points: ["Share your products with partners", "Keep your lending policies up to date", "Your own profile, approved by 9paisa"], href: "/sign-in?mode=register" },
];

const reasons = [
  ["⚖", "Wide choice", "Ten loan types, credit score guides and more than 25 free calculators, all in one place."],
  ["☺", "Guided by AI", "Loan Copilot explains your options in plain words and helps you prepare before you apply."],
  ["🔒", "Private by design", "Calculators run in your browser and save nothing. Checking eligibility never affects your credit score."],
  ["☏", "Help when you need it", "Signed-in users can reach the 9paisa team through Help & Support."],
];

const steps = [
  ["Check", "Use the free calculators to see your EMI and how much you could borrow."],
  ["Understand", "Ask Loan Copilot about lenders, rules and documents, or upload your statements."],
  ["Apply prepared", "Go to the lender with the right amount, the right documents and fewer surprises."],
];

const calculatorCards = [
  { title: "Loan EMI Calculators", icon: "%", tone: "violet", tools: ["personal-loan-emi", "business-loan-emi", "home-loan-emi", "mudra-loan-emi"] },
  { title: "Loan Eligibility Calculators", icon: "✓", tone: "green", tools: ["personal-loan-eligibility", "home-loan-eligibility", "personal-loan-prepayment", "home-loan-prepayment"] },
  { title: "Investment Calculators", icon: "↗", tone: "blue", tools: ["fixed-deposit", "post-office-fd", "daily-sip", "sip"] },
];
const calculatorNames = new Map(calculatorGroups.flatMap(({ tools }) => tools.map(({ slug, name }) => [slug, name])));

function SlideArt({ art }) {
  if (art === "gauge") return <div className="hm-art-gauge" aria-hidden="true"><span /><b>₹</b></div>;
  if (art === "score") return <div className="hm-art-score" aria-hidden="true"><b>750+</b><small>Good score</small></div>;
  return <div className="hm-art-chat" aria-hidden="true"><i /><i /><i /></div>;
}

function ServiceArt({ art }) {
  const glyph = { chat: "☺", doc: "▤", list: "☑", bank: "🏛" }[art];
  return <div className={`hm-service-art hm-service-art-${art}`} aria-hidden="true"><span>{glyph}</span><i /><i /><i /></div>;
}

export default function MarketplaceHome({ products, productUrl, accountHref, signedIn }) {
  const [slide, setSlide] = useState(0);
  const [search, setSearch] = useState("");
  const query = search.trim().toLowerCase();
  const allTiles = tileGroups.flatMap(({ items }) => items);
  const matches = query ? [
    ...products.filter(({ name, description }) => `${name} ${description}`.toLowerCase().includes(query)).map(({ slug, name }) => [name, productUrl(slug)]),
    ...allTiles.filter(([name]) => name.toLowerCase().includes(query)).map(([name, , href]) => [name, href]),
  ].filter(([, href], index, list) => list.findIndex(([, other]) => other === href) === index).slice(0, 8) : [];
  const current = slides[slide];

  // phones: swipe the highlight banner left / right
  const touchX = useRef(null);
  const swipeStart = (event) => { touchX.current = event.touches[0].clientX; };
  function swipeEnd(event) {
    if (touchX.current === null) return;
    const dx = event.changedTouches[0].clientX - touchX.current;
    touchX.current = null;
    if (Math.abs(dx) < 40) return;
    setSlide((s) => (s + (dx < 0 ? 1 : -1) + slides.length) % slides.length);
  }

  const partnerHref = signedIn ? "/#/partner-apply" : "/sign-in?mode=register";
  // signed in, the sign-in links go to the workspace (or, for the partner sign-up links, to the partner application)
  const link = (href) => !signedIn || !href.startsWith("/sign-in") ? href : href.includes("register") ? partnerHref : accountHref;

  return <div className="hm">
    <section className="hm-hero">
      <div className="mp-wrap hm-hero-grid">
        <div className="hm-hero-copy">
          <p className="hm-kicker">9paisa · loans made clear</p>
          <h1>One place to plan your <strong>Loans, Credit &amp; Money</strong></h1>
          <p>Compare loan options, check your eligibility for free and get guided help from Loan Copilot before you apply.</p>
          <ul className="hm-hero-points">
            <li><span aria-hidden="true">✦</span>One stop for loans, credit and calculators</li>
            <li><span aria-hidden="true">⚡</span>Quick, simple and free to start</li>
          </ul>
        </div>
        <div className="hm-promo">
          <a className={`hm-slide hm-slide-${current.tone}`} href={link(current.href)} aria-live="polite" onTouchStart={swipeStart} onTouchEnd={swipeEnd}>
            <div className="hm-slide-copy">
              <span className="hm-slide-kicker">{current.kicker}</span>
              <h2>{current.title}</h2>
              <p>{current.copy}</p>
              <span className="hm-slide-action">{current.action} <span aria-hidden="true">→</span></span>
            </div>
            <SlideArt art={current.art} />
          </a>
          <div className="hm-dots" aria-label="Highlights">
            {slides.map(({ title }, i) => <button key={title} type="button" aria-label={title} aria-pressed={slide === i} onClick={() => setSlide(i)} />)}
          </div>
        </div>
      </div>
    </section>

    <div className="mp-wrap">
      <div className="hm-tiles" id="products">
        {tileGroups.map(({ title, items }) => <section key={title}>
          <h2>{title}</h2>
          <div className="hm-tile-grid">
            {items.map(([label, icon, href, tone, badge]) => <a key={label} href={href} className={`hm-tile hm-tone-${tone}`}>
              <span className="hm-tile-icon" aria-hidden="true">{icon}</span>
              {badge && <em className="hm-tile-badge">{badge}</em>}
              <span className="hm-tile-label">{label}</span>
            </a>)}
          </div>
        </section>)}
      </div>

      <AccountBand signedIn={signedIn} />

      <section className="hm-copilot" aria-labelledby="hm-copilot-title">
        <div className="hm-phones" aria-hidden="true">
          <div className="hm-phone hm-phone-back">
            <div className="hm-phone-bar"><b>Document Chat</b></div>
            <div className="hm-phone-tiles"><span><small>Avg. balance</small>₹48,200</span><span><small>Bounces</small>0</span></div>
            <div className="hm-phone-chart">{[38, 62, 48, 80, 56, 70].map((h, i) => <i key={i} style={{ height: `${h}%` }} />)}</div>
            <p className="hm-phone-caption">Bank statement · 6 months</p>
          </div>
          <div className="hm-phone hm-phone-front">
            <div className="hm-phone-bar"><span className="hm-phone-logo">9</span><b>Loan Copilot</b></div>
            <p className="hm-bubble hm-bubble-me">Can I get a personal loan on a ₹50,000 salary?</p>
            <p className="hm-bubble">Likely yes. Lenders look at your income, existing EMIs and credit score. Share your salary slips and I’ll estimate the amount.</p>
            <p className="hm-bubble hm-bubble-me">What documents do I need?</p>
            <div className="hm-phone-input"><span>Ask anything…</span><b>🎙</b></div>
          </div>
        </div>
        <div className="hm-copilot-copy">
          <p className="hm-kicker">Loan Copilot by 9paisa</p>
          <h2 id="hm-copilot-title">Get answers, not paperwork</h2>
          <ul>{copilotPoints.map(([icon, text]) => <li key={text}><span aria-hidden="true">{icon}</span>{text}</li>)}</ul>
          <div className="hm-copilot-actions">
            <a className="hm-btn hm-btn-primary" href={accountHref}>{signedIn ? "Open Loan Copilot" : "Start free with Loan Copilot"} <span aria-hidden="true">→</span></a>
            {!signedIn && <a className="hm-btn hm-btn-ghost" href="/sign-in">I already have an account</a>}
          </div>
        </div>
      </section>

      <section className="hm-search" role="search">
        <label htmlFor="marketplace-product-search" className="sr-only">Search loans, credit guides and calculators</label>
        <span aria-hidden="true">⌕</span>
        <input id="marketplace-product-search" type="search" placeholder="Search loans, credit guides or calculators"
          value={search} onChange={(event) => setSearch(event.target.value)} />
        {query && <div className="hm-search-results" aria-live="polite">
          {matches.length ? matches.map(([name, href]) => <a key={href} href={href}>{name} <span aria-hidden="true">→</span></a>)
            : <p>Nothing matches your search.</p>}
        </div>}
      </section>

      <section className="hm-services" aria-labelledby="hm-services-title">
        <h2 id="hm-services-title">What 9paisa offers</h2>
        <p className="hm-section-intro">Tools for people planning a loan, and for the partners and bankers who help them.</p>
        <div className="hm-service-grid">
          {services.map(({ title, tag, tone, art, points, href }) => <article key={title} className={`hm-service hm-tone-${tone}`}>
            <ServiceArt art={art} />
            <div>
              <span className="hm-service-tag">{tag}</span>
              <h3>{title}</h3>
              <ul>{points.map((point) => <li key={point}>{point}</li>)}</ul>
              <a className="hm-btn hm-btn-dark" href={link(href)}>Know more</a>
            </div>
          </article>)}
        </div>
      </section>

      <section className="hm-why" aria-labelledby="hm-why-title">
        <div className="hm-why-lead">
          <h2 id="hm-why-title">Plan, compare and apply for loans with confidence</h2>
          <p>9paisa brings loan guides, free calculators and an AI loan advisor together, so you can decide before you apply.</p>
          <a className="hm-btn hm-btn-outline" href="/marketplace/learn">Read our guides</a>
        </div>
        <div className="hm-why-grid">
          {reasons.map(([icon, title, text]) => <article key={title}>
            <span aria-hidden="true">{icon}</span><h3>{title}</h3><p>{text}</p>
          </article>)}
        </div>
      </section>

      <section className="hm-how" aria-labelledby="hm-how-title">
        <div className="hm-how-lead">
          <span className="hm-ribbon">How it works</span>
          <h2 id="hm-how-title">From first question to a ready application</h2>
          <ul>
            <li>Free to start</li><li>No credit score impact</li><li>English, Hindi and Marathi</li>
          </ul>
        </div>
        <ol className="hm-steps">
          {steps.map(([title, text], index) => <li key={title}><b>{index + 1}</b><h3>{title}</h3><p>{text}</p></li>)}
        </ol>
      </section>
    </div>

    <section className="hm-calculators" aria-labelledby="hm-calculators-title">
      <div className="mp-wrap">
        <h2 id="hm-calculators-title">Plan Smart with Calculators</h2>
        <p className="hm-section-intro">Estimate monthly repayments, check how much you could borrow, or see how your savings might grow.</p>
        <div className="hm-calc-grid">
          {calculatorCards.map(({ title, icon, tone, tools }) => <article key={title} className={`hm-tone-${tone}`}>
            <h3>{title}<span aria-hidden="true">{icon}</span></h3>
            {tools.map((slug) => <a key={slug} href={calculatorPath(slug)}>{calculatorNames.get(slug)}<span aria-hidden="true">›</span></a>)}
          </article>)}
        </div>
      </div>
    </section>

    <div className="mp-wrap">
      <section className="hm-duo">
        <article className="hm-duo-learn">
          <div className="hm-duo-icon" aria-hidden="true">📘</div>
          <h2>Learn &amp; Resources</h2>
          <p>Short, practical guides on EMIs, interest rates, credit reports and avoiding loan fraud.</p>
          <a className="hm-btn hm-btn-light" href="/marketplace/learn">Read guides <span aria-hidden="true">›</span></a>
        </article>
        <article className="hm-duo-partner">
          <div className="hm-duo-icon" aria-hidden="true">🤝</div>
          <h2>Work with 9paisa</h2>
          <p>Are you a DSA, connector or bank employee? Join as a Channel Partner or Banking Partner.</p>
          <a className="hm-btn hm-btn-light" href={partnerHref}>Become a partner <span aria-hidden="true">›</span></a>
        </article>
      </section>

      <section className="mp-section mp-faq hm-faq" id="marketplace-help">
        <h2>Frequently asked questions</h2>
        <details><summary>What is 9paisa?</summary><p>9paisa is a place to plan loans. It brings together loan guides, credit score guides, free calculators and Loan Copilot, an AI loan advisor that answers your questions and reads your financial documents.</p></details>
        <details><summary>Is 9paisa a lender?</summary><p>No. Loans are approved and paid by banks and NBFCs. 9paisa helps you understand your options and prepare before you apply.</p></details>
        <details><summary>Can I use the calculators without signing in?</summary><p>Yes. All calculators and guides are free to use as a guest, and nothing you enter is saved.</p></details>
        <details><summary>Does checking eligibility affect my credit score?</summary><p>No. The calculators do not request a credit report.</p></details>
        <details><summary>What should I compare before taking a loan?</summary><p>Compare the interest rate, processing fees, repayment term and total cost. Check how the monthly payment fits your budget.</p></details>
        <details><summary>Where can I access Loan Copilot?</summary><p><a href={accountHref}>{signedIn ? "Open Loan Copilot" : "Sign in or create a free account"}</a> to start.</p></details>
      </section>
    </div>
  </div>;
}
