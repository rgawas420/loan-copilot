import EmiCalculator from "./EmiCalculator.jsx";
import { calculatorPath } from "./calculators.js";
import { homeLoanPage as page, homeLoanToValue } from "./homeLoanPage.js";
import { BottomBar, Cards, Closing, EmiExamples, FeaturesWithHelps, Hero, JumpNav, Offers, PointCards, QuickCheck, Table, Terms, Timeline, WhatIs } from "./LongLoanParts.jsx";
import art from "./loan-copilot-feature.webp";

// The dedicated Home Loan page at /marketplace/home-loan. Layout parts are shared with the other long loan pages
// (LongLoanParts.jsx); every word and figure comes from homeLoanPage.js.

const sectionLinks = [
  ["blp-offers", "Compare offers"], ["blp-emi", "EMI calculator"], ["blp-types", "Types"], ["blp-rates", "Interest rates"],
  ["blp-eligibility", "Eligibility"], ["blp-documents", "Documents"], ["blp-fees", "Fees and charges"],
  ["blp-tax", "Tax benefits"], ["blp-faq", "FAQs"],
];

const quickCheck = { ...page.quickCheck, propertyShare: homeLoanToValue };

export default function HomeLoanPage({ accountHref }) {
  const { hero, emiExample, tax, pmay } = page;
  return <div className="pl blp">
    <Hero hero={hero} buttonLabel="Compare home loan offers"><QuickCheck accountHref={accountHref} config={quickCheck} /></Hero>
    <JumpNav links={sectionLinks} />
    <div className="mp-wrap pl-body">
      <nav className="pl-breadcrumb" aria-label="Breadcrumb"><a href="/">Home</a><span> / Home Loan</span></nav>

      <Offers title="Compare home loan offers" offers={page.offers}
        intro="Sample offers by type of lender, to compare rate, fee and loan size. They are illustrations, not live quotes; your rate depends on your income, credit score and property." />

      <WhatIs title="What is a home loan?" paragraphs={page.what} art={art} />

      <FeaturesWithHelps title="Features of home loans" intro="The main terms to compare before you choose a home loan."
        features={page.features} helps={page.helps} accountHref={accountHref} />

      <section id="blp-emi" className="pl-section pl-emi">
        <h2>Home loan EMI calculator</h2>
        <p>Enter the amount, interest rate and repayment period. Try a shorter tenure too: it raises the EMI but saves a lot of interest.</p>
        <EmiCalculator presets={[25, 50, 75, 100, 200]} start={{ amount: 5000000, rate: 8.5, months: 240 }} />
        <h3>EMI examples at {emiExample.rate}% a year</h3>
        <EmiExamples {...emiExample} />
        <p className="blp-note">Illustration only, excluding fees, insurance and taxes.</p>
      </section>

      <section id="blp-types" className="pl-section">
        <h2>Types of home loans</h2>
        <p>Pick the loan that matches what you are buying or building, and how you want to repay it.</p>
        <Cards items={page.types} />
      </section>

      <section id="blp-rates" className="pl-section">
        <h2>Home loan interest rates</h2>
        <p>Home loans are among the cheapest loans because the property secures them. Your rate depends on the factors below.</p>
        <h3>What affects your interest rate</h3>
        <Terms items={page.rateFactors} />
        <h3>Typical rates by type of lender</h3>
        <Table caption="Typical home loan rates by type of lender" head={["Lender type", "Rate a year", "Notes"]} rows={page.rateRanges} />
        <p className="blp-note">Indicative ranges, not quotes; floating rates move with the benchmark. Every lender must give you a Key Facts Statement with the annual percentage rate (APR) and all charges before you sign: compare those.</p>
      </section>

      <section className="pl-section">
        <h2>Floating vs fixed home loan rates</h2>
        <p>The rate type decides what happens to your EMI when interest rates change.</p>
        <Table caption="Floating, fixed and hybrid rates compared" head={page.rateTypes.head.map((cell) => cell || "Feature")} rows={page.rateTypes.rows} />
      </section>

      <section id="blp-eligibility" className="pl-section">
        <h2>Home loan eligibility criteria</h2>
        <p>Criteria vary by lender. These are the most common.</p>
        <Table caption="Home loan eligibility" head={["Criteria", "Usual requirement"]} rows={page.eligibility} />
      </section>

      <section className="pl-section">
        <h2>How much home loan can I get?</h2>
        <p>The amount depends on several things together. The quick check at the top of this page gives a first estimate.</p>
        <Terms items={page.amountFactors} />
        <p><a href={calculatorPath("home-loan-eligibility")}>Estimate your amount with the eligibility calculator <span aria-hidden="true">→</span></a></p>
      </section>

      <section id="blp-documents" className="pl-section">
        <h2>Documents required for a home loan</h2>
        <p>You need documents about yourself, your income and the property. Lenders may ask for more.</p>
        <Table caption="Documents required" head={["Requirement", "Documents"]} rows={page.documents} />
      </section>

      <section className="pl-section">
        <h2>How to apply for a home loan</h2>
        <ol>{page.apply.map((step) => <li key={step}>{step}</li>)}</ol>
      </section>

      <section className="pl-section">
        <h2>Things to know before applying</h2>
        <Terms items={page.thingsToKnow} />
      </section>

      <section className="pl-section">
        <h2>How long does a home loan take?</h2>
        <p>Sanction is usually quick; the property checks take longer. Clear property papers are the biggest thing you control.</p>
        <Timeline steps={page.timeline} />
      </section>

      <section id="blp-fees" className="pl-section">
        <h2>Home loan fees and charges</h2>
        <p>Besides interest, these charges add to the cost. Ask for all of them in writing.</p>
        <Table caption="Home loan fees and charges" head={["Charge", "What to expect"]} rows={page.fees} />
      </section>

      <section id="blp-tax" className="pl-section">
        <h2>Home loan tax benefits</h2>
        <p>{tax.intro}</p>
        <Table caption="Home loan tax benefits" head={["Benefit", "Deduction", "Tax regime"]} rows={tax.rows} />
        <ul>{tax.notes.map((note) => <li key={note}>{note}</li>)}</ul>
      </section>

      <section className="pl-section blp-schemes blp-schemes-single">
        <article>
          <h2>{pmay.title}</h2>
          <p>{pmay.copy}</p>
          <ul>{pmay.list.map((item) => <li key={item}>{item}</li>)}</ul>
          <p className="blp-note">{pmay.note}</p>
        </article>
      </section>

      <section className="pl-section">
        <h2>Home loans for different borrowers</h2>
        <PointCards items={page.segments} />
      </section>

      <section className="pl-section">
        <h2>How to choose the right home loan</h2>
        <Table caption="Choosing a home loan" head={["If your priority is", "Consider"]} rows={page.choose} />
      </section>

      <section className="pl-section">
        <h2>How to improve your approval chances</h2>
        <Terms items={page.improve} />
      </section>

      <Closing name="Home loan" accountHref={accountHref} faq={page.faq} guides={page.guides}
        next={["Ready to prepare your home loan application?", "Loan Copilot works through your income and the property with you, lists the documents your lender will ask for and flags gaps before you apply."]} />
    </div>
    <BottomBar text="Planning a home loan?" />
  </div>;
}
