import logoMark from "../assets/logo-mark.png";
import { calculatorPath } from "./calculators.js";
import "./marketplaceFooter.css";

const quickLinks = [
  ["Credit Score", "/marketplace/credit-score"],
  ["Personal Loan", "/marketplace/personal-loan"],
  ["Business Loan", "/marketplace/business-loan"],
  ["Home Loan", "/marketplace/home-loan"],
  ["Loan Against Property", "/marketplace/loan-against-property"],
];

const resources = [
  ["Personal Loan Eligibility", "/marketplace/personal-loan#pl-eligibility"],
  ["Interest Rates and Charges", "/marketplace/personal-loan#pl-rates"],
  ["Understanding Credit Reports", "/marketplace/credit-score"],
  ["Loan Prepayment", calculatorPath("personal-loan-prepayment")],
];

const tools = [
  ["₹", "EMI", "/marketplace/emi-calculator"],
  ["%", "GST", calculatorPath("gst")],
  ["↗", "SIP", calculatorPath("sip")],
  ["FD", "Fixed Deposit", calculatorPath("fixed-deposit")],
];

export default function MarketplaceFooter({ accountHref, signedIn }) {
  const columns = [
    { title: "9paisa", links: [
      ["Marketplace", "/"], ["Explore Products", "/#products"], ["Help & FAQs", "/#marketplace-help"],
    ] },
    { title: "Quick Links", links: quickLinks },
    { title: "Learn & Resources", links: resources },
  ];
  const accountLabel = signedIn ? "Open Copilot" : "Sign In";

  return <footer className="mp-footer">
    <div className="mp-wrap mp-footer-columns">
      <a href="/" className="mp-brand mp-footer-brand"><img src={logoMark} alt="" width="30" height="30" />9paisa</a>
      {columns.map(({ title, links }) => <nav key={title} aria-label={title}>
        <h2>{title}</h2>
        {links.map(([label, href]) => <a key={href} href={href}>{label}</a>)}
      </nav>)}
      <section className="mp-footer-account">
        <h2>Loan Copilot</h2>
        <a className="mp-footer-account-link" href={accountHref}>{accountLabel} <span aria-hidden="true">→</span></a>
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
        <small>Loan Copilot &amp; Financial Marketplace</small>
      </div>
    </div>
  </footer>;
}
