import { useEffect } from "react";
import logoMark from "../assets/logo-mark.png";
import { loadSkinFonts } from "../skin.js";
import MarketplaceMenu from './MarketplaceMenu.jsx';
import MarketplaceHome from './MarketplaceHome.jsx';
import MarketplaceFooter from './MarketplaceFooter.jsx';
import LoanLanding from "./LoanLanding.jsx";
import LoanEligibility from "./LoanEligibility.jsx";
import CalculatorGuide from "./CalculatorGuide.jsx";
import FixedDepositCalculator from "./FixedDepositCalculator.jsx";
import GstCalculator from "./GstCalculator.jsx";
import SipCalculator from "./SipCalculator.jsx";
import LoanEmiPage, { loanEmiProfiles } from "./LoanEmiPage.jsx";
import LoanPrepayment from "./LoanPrepayment.jsx";
import EmiCalculator from './EmiCalculator.jsx';
import LoanProductPage from './LoanProductPage.jsx';
import { productPages } from './productPages.js';
import { calculatorGroups, calculatorPath } from "./calculators.js";
import { loanTopics } from "./loanNavigation.js";
import './marketplace.css';

const products = [
  { slug: "personal-loan", name: "Personal Loan", icon: "₹", category: "Loans", description: "Plan for a large expense or consolidate existing debt.", details: "Compare the annual interest rate, processing fee and repayment term. Longer terms can reduce the monthly payment while increasing total interest." },
  { slug: "business-loan", name: "Business Loan", icon: "↗", category: "Loans", description: "Explore financing for working capital or expansion.", details: "Match the repayment schedule to your business cash flow. Lenders may review turnover, business vintage and recent bank statements." },
  { slug: "home-loan", name: "Home Loan", icon: "⌂", category: "Loans", description: "Plan financing for buying or building a home.", details: "Budget for your down payment, registration costs and changes to floating rates. Check whether your lender finances construction in stages." },
  { slug: "loan-against-property", name: "Loan Against Property", icon: "▤", category: "Loans", description: "Understand borrowing against an owned property.", details: "The lender values your property and checks title documents before assessing the loan amount. Review the cost and obligations of secured borrowing." },
  { slug: "credit-score", name: "Credit Score", icon: "◎", category: "Credit", description: "Understand credit reports and how lenders use them.", details: "Review repayment history, outstanding balances and recent enquiries. If an entry looks incorrect, contact the bureau and the lender that reported it." },
  { slug: "emi-calculator", name: "EMI Calculator", icon: "%", category: "Tools", description: "Estimate monthly payments and total interest.", details: "Enter a loan amount, annual interest rate and repayment period to estimate monthly payments." },
];

const url = (slug) => `/marketplace/${slug}`;

export default function Marketplace({ path, signedIn }) {
  useEffect(loadSkinFonts, []);
  const selected = products.find((product) => path === url(product.slug));
  const selectedCalculator = calculatorGroups.flatMap((group) => group.tools).find(({ slug }) => path === calculatorPath(slug));
  const guideCalculator = selectedCalculator ?? (selected?.slug === "emi-calculator" ? { ...selected, type: "emi" } : null);
  const topic = loanTopics.find(({ href }) => path === href);
  const parentLoan = topic && products.find(({ slug }) => slug === topic.category);
  const pageTitle = selectedCalculator?.name ?? selected?.name ?? topic?.label;
  const home = path === "/";
  const accountHref = signedIn ? "/copilot" : "/sign-in";
  return <div className="mp">
    <header className="mp-header">
      <div className="mp-utility">
        <nav className="mp-header-wrap mp-utility-links" aria-label="Quick links">
          <a href="/#marketplace-help"><span aria-hidden="true">?</span>Help &amp; FAQs</a>
          <a href={url("emi-calculator")}><span aria-hidden="true">%</span>EMI tools</a>
        </nav>
      </div>
      <div className="mp-header-wrap mp-nav">
        <a href="/" className="mp-brand mp-wordmark"><img src={logoMark} alt="" width="32" height="32" />9paisa</a>
        <MarketplaceMenu products={products} productUrl={url} currentPath={path} />
        <a className="mp-sign-in" href={accountHref}>{signedIn ? "Open Copilot" : "Sign In"}</a>
      </div>
    </header>
    <main>
      {home ? <MarketplaceHome products={products} productUrl={url} accountHref={accountHref} signedIn={signedIn} /> :
        selectedCalculator?.slug === "fixed-deposit" ? <FixedDepositCalculator /> :
        selectedCalculator?.slug === "gst" ? <GstCalculator /> :
        (selectedCalculator && Object.hasOwn(loanEmiProfiles, selectedCalculator.slug)) ?
          <LoanEmiPage key={path} accountHref={accountHref} calculator={selectedCalculator.slug} /> :
        (selectedCalculator?.type === "sip" || selectedCalculator?.type === "daily") ?
          <SipCalculator key={path} daily={selectedCalculator.type === "daily"} /> :
        selectedCalculator?.type === "eligibility" ? <LoanEligibility key={path} accountHref={accountHref} personal={selectedCalculator.slug === "personal-loan-eligibility"} /> :
        selectedCalculator?.type === "prepayment" ? <LoanPrepayment key={path} accountHref={accountHref} personal={selectedCalculator.slug === "personal-loan-prepayment"} /> :
        (selected && !topic && Object.hasOwn(productPages, selected.slug)) ?
          <LoanProductPage key={path} slug={selected.slug} accountHref={accountHref} /> :
        parentLoan || selected?.category === "Loans" ?
          <LoanLanding key={path} accountHref={accountHref} product={parentLoan ?? selected} topic={topic} /> : <section className="mp-wrap mp-section mp-detail">
        <nav aria-label="Breadcrumb"><a href="/">Home</a>{pageTitle && <span> / {pageTitle}</span>}</nav>
        <h1>{pageTitle ?? "Page not found"}</h1>
        {selectedCalculator?.type === "emi" ? <><p>Estimate the monthly payment and total interest from your loan amount, interest rate and tenure.</p><EmiCalculator /></> :
          selected ? <><p>{selected.details}</p>{selected.slug === "emi-calculator" ? <EmiCalculator /> :
          <a className="mp-button" href={url("emi-calculator")}>Estimate monthly payments</a>}</> : <a className="mp-button" href="/">Browse products</a>}
      </section>}
      {guideCalculator && guideCalculator.slug !== "personal-loan-eligibility" && <CalculatorGuide calculator={guideCalculator} />}
    </main>
    <MarketplaceFooter accountHref={accountHref} signedIn={signedIn} />
  </div>;
}
