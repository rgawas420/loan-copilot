import AccountBand from "./AccountBand.jsx";
import { useRef } from "react";
import EmiCalculator from "./EmiCalculator.jsx";
import { calculatorPath } from "./calculators.js";
import { businessLoanGuidance } from "./businessLoanGuidance.js";
import { loanLandingDetails, loanTopicDetails } from "./loanLandingDetails.js";
import { loanTopics } from "./loanNavigation.js";
import { topicContent } from "./topicContent.js";
import { TabArrows, useSectionTabs } from "./sectionTabs.jsx";
import businessArt from "./loan-copilot-feature.webp";
import "./businessLoan.css";

const benefits = [
  ["↗", "Working capital", "Plan for inventory, supplier payments and everyday costs."],
  ["▣", "Equipment and expansion", "Estimate repayments before making a larger investment."],
  ["%", "Repayment estimates", "Adjust the amount, interest rate and tenure to compare scenarios."],
  ["✓", "Application preparation", "Review which business and financial records to gather."],
];

const fundingOptions = [
  ["Working capital loan", "Cover a gap between paying suppliers and collecting customer invoices.", "/marketplace/loans/working-capital-loan"],
  ["Small business loan", "Plan a fixed amount for new stock, equipment or expansion.", "/marketplace/loans/small-business-loan"],
  ["MSME loan", "Review the business records and registration details a lender may request.", "/marketplace/loans/msme-loan"],
];

const faq = [
  ["What is the difference between a term loan and working capital finance?", "A term loan typically funds a specific expense and repays on a fixed schedule. Working capital finance can address recurring gaps between expenses and receipts."],
  ["Do business loans require collateral?", "It depends on the lender and the facility. Ask what security or guarantees apply and how they affect costs and terms."],
  ["Does the EMI estimate include fees?", "The estimate uses the amount, interest rate and tenure you enter. Ask the lender for a written breakdown of fees and total repayment."],
];

const businessDocuments = [
  "Identity and address proof for owners or authorised signatories",
  "Business registration and ownership records",
  "Recent bank statements and existing loan details",
  "Financial statements, tax returns, or invoices as requested",
];

export default function LoanLanding({ accountHref, signedIn, product, topic }) {
  const business = product.slug === "business-loan";
  const slug = topic?.href.split("/").at(-1);
  const guidance = businessLoanGuidance[slug];
  const details = loanLandingDetails[product.slug];
  const specificDetails = loanTopicDetails[slug];
  const relatedOptions = (business ? fundingOptions : details.options.map((option) => {
    const { label, description, href } = loanTopics.find((item) => item.href === `/marketplace/loans/${option}`);
    return [label, description, href];
  })).filter(([, , href]) => href !== topic?.href);
  const documents = business ? businessDocuments : product.slug === "loan-against-property" && topic ?
    ["Identity and address proof", "Recent bank statements or income records"] : details.documents;
  const calculator = specificDetails?.calculator ?? (business ? "business-loan-emi" : details.calculator);
  const title = topic?.label ?? product.name;
  const content = topicContent[slug];
  const tabs = useRef(null);
  useSectionTabs(tabs);
  const sectionLinks = [["bl-options", "Funding options"], ["bl-documents", "Documents checklist"], ["bl-faq", "FAQs"]];
  return <div className="bl">
    <section className="bl-hero">
      <div className="mp-wrap bl-hero-grid">
        <div className="bl-intro">
          <nav aria-label="Breadcrumb"><a href="/">Home</a>
            {topic ? <> / <a href={`/marketplace/${product.slug}`}>{product.name}</a><span> / {title}</span></> : <span> / {title}</span>}
          </nav>
          <h1>{title}</h1>
          <p>{topic?.description ?? (business ? "Plan funding for day-to-day expenses, equipment, or your next phase of growth. Start by estimating what your business can repay each month." : product.details)}</p>
          <div className="bl-benefits">
            <ul>
              {(business ? benefits : benefits.slice(2)).map(([icon, title, description]) => <li key={title}>
                <span aria-hidden="true">{icon}</span>
                <div><strong>{title}</strong><p>{description}</p></div>
              </li>)}
            </ul>
            <img src={businessArt} alt="" decoding="async" />
          </div>
          <nav className="bl-hero-links" aria-label="Loan resources">
            {sectionLinks.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}
          </nav>
        </div>
        <section id="bl-planner" className="bl-planner">
          <div className="bl-planner-heading"><h2>{title} planner</h2></div>
          <div className="bl-planner-body">
            <EmiCalculator />
            <a className="bl-action" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
            <p>{guidance?.[2] ?? specificDetails?.note ?? "Estimates use your inputs. Actual loan terms depend on the lender."}</p>
          </div>
        </section>
      </div>
    </section>
    {/* phones only: the same links as a sticky tab bar below the hero (hidden above 760px) */}
    <nav className="bl-tabs" aria-label="On this page" ref={tabs}>
      <div data-tabs>{sectionLinks.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</div>
      <TabArrows />
    </nav>

    <div className="mp-wrap bl-content">
      <AccountBand signedIn={signedIn} loan={title} />
      {content && <section className="bl-about" aria-labelledby="bl-about-heading">
        <h2 id="bl-about-heading">Is this right for you?</h2>
        <p className="bl-suits">{content.suits}</p>
        <div className="bl-about-grid">
          <article><h3><span aria-hidden="true">◎</span>What lenders look at</h3><ul>{content.lenders.map((item) => <li key={item}>{item}</li>)}</ul></article>
          <article><h3><span aria-hidden="true">✓</span>What to check before you apply</h3><ul>{content.check.map((item) => <li key={item}>{item}</li>)}</ul></article>
        </div>
      </section>}
      {guidance && <section>
        <h2>What to prepare</h2>
        <p>{guidance[0]}</p>
      </section>}
      <section id="bl-options">
        <h2>{topic ? "Related loan options" : "Explore funding options"}</h2>
        <div className="bl-option-grid">
          {relatedOptions.map(([title, description, href]) => <article key={href}>
            <h3>{title}</h3><p>{description}</p><a href={href}>Read the guide <span aria-hidden="true">→</span></a>
          </article>)}
        </div>
      </section>
      <section id="bl-documents" className="bl-checklist">
        <div>
          <h2>Prepare for a loan application</h2>
          <p>Requirements vary by lender and loan type. Ask which documents apply to your application.</p>
          <ul>
            {documents.map((document) => <li key={document}>{document}</li>)}
            {(guidance?.[1] ?? specificDetails?.document) && <li>{guidance?.[1] ?? specificDetails.document}</li>}
          </ul>
        </div>
        <aside><h3>Compare the total cost</h3>
          <p>Review interest, fees, repayment frequency, and the effect of payments on your budget.</p>
          <a href={calculatorPath(calculator)}>Open EMI calculator <span aria-hidden="true">→</span></a>
          {product.slug === "home-loan" && <>
            <p><a href={calculatorPath("home-loan-eligibility")}>Estimate home loan eligibility <span aria-hidden="true">→</span></a></p>
            <p><a href={calculatorPath("home-loan-prepayment")}>Compare prepayment options <span aria-hidden="true">→</span></a></p>
          </>}
        </aside>
      </section>
      <section id="bl-faq" className="bl-faq">
        <h2>{title} FAQs</h2>
        {[...(content?.faq ?? []), ...(business ? faq : [faq.at(-1)])].map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
      </section>
    </div>
  </div>;
}
