import EmiCalculator from "./EmiCalculator.jsx";
import { calculatorPath } from "./calculators.js";
import { businessLoanPage as page } from "./businessLoanPage.js";
import { BottomBar, Cards, Closing, EmiExamples, FeaturesWithHelps, Hero, JumpNav, Offers, PointCards, QuickCheck, Table, Terms, Timeline, WhatIs } from "./LongLoanParts.jsx";
import art from "./loan-copilot-feature.webp";

// The dedicated Business Loan page at /marketplace/business-loan. Layout parts are shared with the other long loan
// pages (LongLoanParts.jsx); every word and figure comes from businessLoanPage.js.

const sectionLinks = [
  ["blp-offers", "Compare offers"], ["blp-emi", "EMI calculator"], ["blp-types", "Types"], ["blp-schemes", "Government schemes"],
  ["blp-rates", "Interest rates"], ["blp-eligibility", "Eligibility"], ["blp-documents", "Documents"],
  ["blp-fees", "Fees and charges"], ["blp-faq", "FAQs"],
];

const quickCheck = {
  title: "How much could your business borrow?", incomeLabel: "Monthly business profit (₹)", incomeWord: "profit",
  income: 150000, existing: 20000, years: 3, yearOptions: [1, 2, 3, 4, 5], rate: 16, calculator: "business-loan-eligibility",
};

export default function BusinessLoanPage({ accountHref }) {
  const { hero, emiExample } = page;
  return <div className="pl blp">
    <Hero hero={hero} buttonLabel="Compare loan offers"><QuickCheck accountHref={accountHref} config={quickCheck} /></Hero>
    <JumpNav links={sectionLinks} />
    <div className="mp-wrap pl-body">
      <nav className="pl-breadcrumb" aria-label="Breadcrumb"><a href="/">Home</a><span> / Business Loan</span></nav>

      <Offers title="Compare business loan offers" offers={page.offers}
        intro="Sample offers by type of lender, to compare cost, size and speed. They are illustrations, not live quotes; your rate depends on your business and credit profile." />

      <WhatIs title="What is a business loan?" paragraphs={page.what} art={art} />

      <FeaturesWithHelps title="Features of business loans" intro="The main terms to compare before you choose a business loan."
        features={page.features} helps={page.helps} accountHref={accountHref} />

      <section id="blp-emi" className="pl-section pl-emi">
        <h2>Business loan EMI calculator</h2>
        <p>Enter the amount, interest rate and repayment period. Check the EMI against your slowest trading months, not only your best ones.</p>
        <EmiCalculator presets={[5, 10, 25, 50, 100]} start={{ amount: 1000000, rate: 16, months: 36 }} />
        <h3>EMI examples at {emiExample.rate}% a year</h3>
        <EmiExamples {...emiExample} />
        <p className="blp-note">Illustration only, excluding fees and taxes.</p>
      </section>

      <section id="blp-types" className="pl-section">
        <h2>Types of business loans in India</h2>
        <p>Lenders offer different products for different needs. Pick the one that matches what the money is for and how you will repay it.</p>
        <Cards items={page.types} />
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
        <Timeline steps={page.timeline} />
      </section>

      <section id="blp-fees" className="pl-section">
        <h2>Business loan fees and charges</h2>
        <p>Besides interest, lenders charge fees that add to the cost. Ask for all of them in writing.</p>
        <Table caption="Business loan fees and charges" head={["Charge", "What to expect"]} rows={page.fees} />
      </section>

      <section className="pl-section">
        <h2>Business loans for different businesses</h2>
        <PointCards items={page.segments} />
      </section>

      <section className="pl-section">
        <h2>How to choose the right business loan</h2>
        <Table caption="Choosing a business loan" head={["If your priority is", "Consider"]} rows={page.choose} />
      </section>

      <section className="pl-section">
        <h2>How to improve your approval chances</h2>
        <Terms items={page.improve} />
      </section>

      <Closing name="Business loan" accountHref={accountHref} faq={page.faq} guides={page.guides}
        next={["Ready to prepare your application?", "Loan Copilot works through your business’s numbers with you, lists the documents your lender will ask for and flags gaps before you apply."]} />
    </div>
    <BottomBar text="Planning a business loan?" />
  </div>;
}
