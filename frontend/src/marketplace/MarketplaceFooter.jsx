import { useEffect, useState } from "react";
import logoMark from "../assets/logo-mark.png";
import { analyticsState, onAnalyticsChange, setConsent } from "../traffic.js";
import { calculatorPath } from "./calculators.js";
import { creditPath } from "./creditScorePages.js";
import { healthPath } from "./loanHealthPages.js";
import { articlePath } from "./articles.js";
import { billPath } from "./billPayments.js";
import "./marketplaceFooter.css";

const quickLinks = [
  ["Personal Loan", "/marketplace/personal-loan"],
  ["Business Loan", "/marketplace/business-loan"],
  ["Home Loan", "/marketplace/home-loan"],
  ["Loan Against Property", "/marketplace/loan-against-property"],
  ["Gold Loan", "/marketplace/loans/gold-loan"],
];

const creditLinks = [
  ["Credit Score", creditPath()],
  ["Free CIBIL Score", creditPath("free-cibil-score")],
  ["How to Increase CIBIL Score", creditPath("how-to-increase-cibil-score")],
  ["Credit Report", creditPath("credit-report")],
  ["Dispute Resolution", creditPath("credit-score-dispute-resolution")],
  ["Loan Readiness Check", healthPath("loan-readiness-check")],
];

const calculatorLinks = [
  ["Loan Eligibility", calculatorPath("personal-loan-eligibility")],
  ["Loan Prepayment", calculatorPath("personal-loan-prepayment")],
  ["Mutual Fund", calculatorPath("mutual-fund")],
  ["Recurring Deposit", calculatorPath("recurring-deposit")],
  ["NPS", calculatorPath("nps")],
];

const resources = [
  ["All guides", articlePath()],
  ["How your EMI is calculated", articlePath("how-emi-is-calculated")],
  ["What lenders check", articlePath("what-lenders-check")],
  ["How to spot a loan fraud", articlePath("avoid-loan-fraud")],
  ["Bill Payments", billPath()],
];

const tools = [
  ["₹", "EMI", "/marketplace/emi-calculator"],
  ["%", "GST", calculatorPath("gst")],
  ["↗", "SIP", calculatorPath("sip")],
  ["FD", "Fixed Deposit", calculatorPath("fixed-deposit")],
];

export default function MarketplaceFooter({ accountHref, signedIn, onAccount }) {
  const columns = [
    { title: "9paisa", links: [
      ["Marketplace", "/"], ["Explore Products", "/#products"], ["Help & FAQs", "/#marketplace-help"],
    ] },
    { title: "Loans", links: quickLinks },
    { title: "Credit Score", links: creditLinks },
    { title: "Calculators", links: calculatorLinks },
    { title: "Learn & Resources", links: resources },
  ];
  const accountLabel = signedIn ? "Sign Out" : "Sign In";
  // phones only: each link column is a +/- accordion, and a round back-to-top button appears after one screen
  const [openColumn, setOpenColumn] = useState(null);
  const [showTop, setShowTop] = useState(false);
  const [analytics, setAnalytics] = useState(analyticsState);
  useEffect(() => onAnalyticsChange(setAnalytics), []);
  useEffect(() => {
    const update = () => setShowTop(window.scrollY > window.innerHeight);
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, []);

  return <footer className="mp-footer">
    <div className="mp-wrap mp-footer-columns">
      <a href="/" className="mp-brand mp-footer-brand"><img src={logoMark} alt="" width="30" height="30" />9paisa</a>
      {columns.map(({ title, links }, index) => <nav key={title} aria-label={title} data-open={openColumn === title ? "" : undefined}>
        <button type="button" className="mp-footer-toggle" aria-expanded={openColumn === title} aria-controls={`mp-footer-links-${index}`}
          onClick={() => setOpenColumn(openColumn === title ? null : title)}>{title}</button>
        <h2>{title}</h2>
        <div className="mp-footer-links" id={`mp-footer-links-${index}`}>
          {links.map(([label, href]) => <a key={href} href={href}>{label}</a>)}
        </div>
      </nav>)}
      <section className="mp-footer-account">
        <h2>9Paisa</h2>
        <a className="mp-footer-account-link" href={accountHref} onClick={onAccount}>{accountLabel} <span aria-hidden="true">→</span></a>
      </section>
    </div>
    <div className="mp-footer-strip">
      <div className="mp-wrap mp-footer-strip-inner">
        <nav aria-label="Marketplace shortcuts">
          <a href="/">Home</a>
          <a href="/#products">Browse Products</a>
          <a href="/#marketplace-help">Help &amp; FAQs</a>
        </nav>
        <button type="button" className="mp-footer-top" onClick={() => window.scrollTo({ top: 0 })}>
          <span aria-hidden="true">↑</span> Back to top
        </button>
      </div>
    </div>
    <div className="mp-wrap mp-footer-tools">
      <nav aria-label="Popular calculators">
        <h2>Popular Calculators</h2>
        <div>{tools.map(([icon, label, href]) => <a key={href} href={href}><span aria-hidden="true">{icon}</span>{label}</a>)}</div>
      </nav>
      <p>Browse products and use public calculators without signing in.</p>
    </div>
    <div className="mp-footer-bottom">
      <div className="mp-wrap">
        <small>© {new Date().getFullYear()} 9paisa</small>
        {analytics.ga && <button type="button" className="mp-footer-cookies" onClick={() => setConsent("")}>Cookie settings</button>}
        <small className="mp-footer-disclaimer">Rates and offers shown are sample data for comparison, not live offers. 9paisa does not take bill payments or check credit scores. Content is general information, not financial advice.</small>
       
      </div>
    </div>
    <button type="button" className="mp-to-top" aria-label="Back to top" hidden={!showTop} onClick={() => window.scrollTo({ top: 0 })}>
      <span aria-hidden="true">↑</span>
    </button>
  </footer>;
}
